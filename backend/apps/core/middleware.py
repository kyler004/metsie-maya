"""Thread- and async-safe request tracing, payload bounds, and latency logging middleware."""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextvars import ContextVar

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

from apps.core.metrics import observe_http_request

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")
logger = logging.getLogger("apps.core.http")


def get_correlation_id() -> str:
    return correlation_id_var.get()


class CorrelationIdMiddleware:
    """Propagates or generates X-Request-ID for tracing and structured logs."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_ID_RE.match(incoming) else str(uuid.uuid4())
        request.correlation_id = request_id  # type: ignore[attr-defined]
        token = correlation_id_var.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            correlation_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response


class MaxBodySizeMiddleware:
    """Rejects oversized HTTP bodies before Django parses JSON payloads."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        raw_length = request.META.get("CONTENT_LENGTH")
        if raw_length:
            try:
                content_length = int(raw_length)
            except ValueError:
                return JsonResponse(
                    {
                        "code": "invalid_content_length",
                        "message": "Invalid Content-Length header.",
                        "details": {},
                        "request_id": get_correlation_id(),
                    },
                    status=400,
                )
            max_bytes = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
            if content_length > max_bytes:
                return JsonResponse(
                    {
                        "code": "payload_too_large",
                        "message": f"Request body exceeds limit of {max_bytes} bytes.",
                        "details": {"max_bytes": max_bytes},
                        "request_id": get_correlation_id(),
                    },
                    status=413,
                )
        return self.get_response(request)


class RequestMetricsMiddleware:
    """Emits PII-free structured request logs and updates bounded-cardinality HTTP metrics."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        started = time.perf_counter()
        response = self.get_response(request)
        duration_s = time.perf_counter() - started

        match = getattr(request, "resolver_match", None)
        route = match.route if match and match.route else "unmatched"
        status_code = getattr(response, "status_code", 500)

        observe_http_request(
            method=request.method,
            route=route,
            status=status_code,
            duration_s=duration_s,
        )

        if route != "health/live":
            logger.info(
                "http_request",
                extra={
                    "method": request.method,
                    "route": route,
                    "status_code": status_code,
                    "duration_ms": round(duration_s * 1000, 2),
                },
            )
        return response
