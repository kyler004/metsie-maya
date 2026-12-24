"""Scaffold smoke & scalability foundation tests."""

from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.test import Client, override_settings

from apps.core.db import iter_chunks
from apps.core.metrics import reset_metrics
from apps.core.pagination import DefaultCursorPagination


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


@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=128)
def test_max_body_size_rejects_oversized_payload_early() -> None:
    response = Client().post(
        "/api/v1/status/",
        data='{"x": "' + ("a" * 256) + '"}',
        content_type="application/json",
    )
    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"
    assert "request_id" in response.json()


@override_settings(DEBUG=False, METRICS_TOKEN="")
def test_metrics_forbidden_outside_debug_without_token() -> None:
    assert Client().get("/metrics").status_code == 403


@override_settings(DEBUG=False, METRICS_TOKEN="secret-metrics-token")
def test_metrics_allows_valid_bearer_token_and_records_routes() -> None:
    reset_metrics()
    c = Client()
    c.get("/api/v1/status/")
    assert c.get("/metrics").status_code == 403
    resp = c.get("/metrics", HTTP_AUTHORIZATION="Bearer secret-metrics-token")
    assert resp.status_code == 200
    body = resp.content.decode("utf-8")
    assert "metsie_http_requests_total" in body
    assert 'route="api/v1/status/"' in body


def test_cursor_pagination_has_deterministic_tie_breaker() -> None:
    pager = DefaultCursorPagination()
    assert pager.page_size == 25
    assert pager.max_page_size == 100
    assert pager.ordering == ("-created_at", "-id")


def test_iter_chunks_bounds_and_output() -> None:
    assert list(iter_chunks(range(5), size=2)) == [[0, 1], [2, 3], [4]]
    with pytest.raises(ValueError):
        list(iter_chunks(range(5), size=0))
    with pytest.raises(ValueError):
        list(iter_chunks(range(5), size=1001))


def test_dev_and_prod_settings_import_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    import base64

    monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 64)
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY_VERSION", "v1")
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY_V1", base64.b64encode(b"k" * 32).decode("ascii"))
    monkeypatch.setenv("BLIND_INDEX_PEPPER", base64.b64encode(b"p" * 32).decode("ascii"))
    for mod in ("config.settings.base", "config.settings.dev", "config.settings.prod"):
        sys.modules.pop(mod, None)
    dev = importlib.import_module("config.settings.dev")
    assert dev.DEBUG is True
    assert isinstance(dev.ALLOWED_HOSTS, list)

    prod = importlib.import_module("config.settings.prod")
    assert prod.DEBUG is False
    assert prod.COOKIE_SECURE is True
    assert prod.EXPOSE_REPLICA_ID is False

    monkeypatch.setenv("DJANGO_SECRET_KEY", "change-me-weak")
    sys.modules.pop("config.settings.prod", None)
    sys.modules.pop("config.settings.base", None)
    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.prod")
