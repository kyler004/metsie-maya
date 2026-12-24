"""Health probes and lightweight API status endpoint."""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

logger = logging.getLogger(__name__)


class ApiStatusSerializer(serializers.Serializer):
    service = serializers.CharField()
    version = serializers.CharField()
    pilot_city = serializers.CharField()
    supported_locales = serializers.ListField(child=serializers.CharField())
    timezone = serializers.CharField()


def health_live_view(_request) -> JsonResponse:
    """Process liveness probe (no database dependency)."""
    return JsonResponse({"status": "ok"}, status=200)


def health_ready_view(_request) -> JsonResponse:
    """Readiness probe verifying pooled PostgreSQL/PostGIS connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1, PostGIS_Version();")
            row = cursor.fetchone()
    except DatabaseError:
        logger.warning("Readiness probe failed: database/PostGIS unavailable")
        return JsonResponse(
            {"status": "unavailable", "checks": {"database": "error"}},
            status=503,
        )

    postgis_version = row[1] if row and len(row) > 1 else "unknown"
    return JsonResponse(
        {
            "status": "ready",
            "checks": {"database": "ok", "postgis": postgis_version},
        },
        status=200,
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
    return Response(payload)
