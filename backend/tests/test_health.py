"""Scaffold smoke tests for health probes, correlation IDs, and API status."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from django.db import DatabaseError
from django.test import Client


def test_health_live_returns_ok_and_correlation_id() -> None:
    client = Client()
    response = client.get("/health/live", HTTP_X_REQUEST_ID="req-test-123")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"] == "req-test-123"


def test_health_live_generates_correlation_id_when_invalid() -> None:
    client = Client()
    response = client.get("/health/live", HTTP_X_REQUEST_ID="bad value !!")
    assert response.status_code == 200
    assert response["X-Request-ID"] != "bad value !!"
    assert len(response["X-Request-ID"]) > 8


def test_health_ready_returns_ready_when_postgis_available() -> None:
    cursor = MagicMock()
    cursor.fetchone.return_value = (1, "3.4 USE_GEOS=1")
    cursor_cm = MagicMock()
    cursor_cm.__enter__.return_value = cursor
    cursor_cm.__exit__.return_value = False

    with patch("apps.core.views.connection.cursor", return_value=cursor_cm):
        response = Client().get("/health/ready")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["checks"]["database"] == "ok"


def test_health_ready_returns_503_on_database_error() -> None:
    with patch("apps.core.views.connection.cursor", side_effect=DatabaseError("down")):
        response = Client().get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_api_status_returns_pilot_metadata() -> None:
    response = Client().get("/api/v1/status/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "metsie-maya-api"
    assert data["pilot_city"] == "yaounde"
    assert data["supported_locales"] == ["fr", "en"]
    assert data["timezone"] == "Africa/Douala"
