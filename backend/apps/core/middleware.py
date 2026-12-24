"""Thread- and async-safe request correlation ID middleware."""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar

from django.http import HttpRequest, HttpResponse

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")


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
