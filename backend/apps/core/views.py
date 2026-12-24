"""Health probes, gated Prometheus metrics, and lightweight API status endpoint."""

from __future__ import annotations

import hashlib
import hmac
import logging
import socket

from django.conf import settings
from django.db import DatabaseError, OperationalError, connection
from django.http import HttpResponse, JsonResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.metrics import record_readiness_check, render_prometheus

logger = logging.getLogger(__name__)
_REPLICA_TAG = hashlib.sha256(socket.gethostname().encode("utf-8")).hexdigest()[:8]


class ApiStatusSerializer(serializers.Serializer):
    service = serializers.CharField()
    version = serializers.CharField()
    pilot_city = serializers.CharField()
    supported_locales = serializers.ListField(child=serializers.CharField())
    timezone = serializers.CharField()


def health_live_view(_request) -> JsonResponse:
    """Process liveness probe (no database dependency)."""
    payload: dict[str, str] = {"status": "ok"}
    if settings.EXPOSE_REPLICA_ID:
        payload["replica"] = _REPLICA_TAG
    return JsonResponse(payload, status=200)


def health_ready_view(_request) -> JsonResponse:
    """Readiness probe verifying pooled PostgreSQL/PostGIS connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1, PostGIS_Version();")
            row = cursor.fetchone()
    except (DatabaseError, OperationalError):
        record_readiness_check("unavailable")
        logger.warning("Readiness probe failed: database/PostGIS unavailable")
        return JsonResponse(
            {"status": "unavailable", "checks": {"database": "error"}},
            status=503,
        )

    record_readiness_check("ready")
    postgis_version = row[1] if row and len(row) > 1 else "unknown"
    payload: dict[str, object] = {
        "status": "ready",
        "checks": {"database": "ok", "postgis": postgis_version},
    }
    if settings.EXPOSE_REPLICA_ID:
        payload["replica"] = _REPLICA_TAG
    return JsonResponse(payload, status=200)


def metrics_view(request) -> HttpResponse:
    """Prometheus text exposition guarded by METRICS_TOKEN outside DEBUG mode."""
    token = settings.METRICS_TOKEN
    if token:
        auth = request.headers.get("Authorization", "")
        expected = f"Bearer {token}"
        if not hmac.compare_digest(auth, expected):
            return HttpResponse("Forbidden", status=403)
    elif not settings.DEBUG:
        return HttpResponse("Forbidden", status=403)

    return HttpResponse(
        render_prometheus(),
        status=200,
        content_type="text/plain; version=0.0.4; charset=utf-8",
    )


@extend_schema(responses={200: ApiStatusSerializer}, tags=["System"])
@api_view(["GET"])
@permission_classes([AllowAny])
def api_status_view(_request: Request) -> Response:
    """Public service metadata endpoint used to smoke-test API connectivity."""
    payload = {
        "service": "metsie-maya-api",
        "version": settings.APP_VERSION,
        "pilot_city": settings.DEFAULT_PILOT_CITY,
        "supported_locales": [code for code, _label in settings.LANGUAGES],
        "timezone": settings.TIME_ZONE,
    }
    response = Response(payload)
    if settings.EXPOSE_REPLICA_ID:
        response["X-Replica-Id"] = _REPLICA_TAG
    return response
