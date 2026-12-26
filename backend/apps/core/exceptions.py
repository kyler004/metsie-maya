"""Consistent API error envelope matching docs/ARCHITECTURE.md."""

from __future__ import annotations

from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.core.middleware import get_correlation_id


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    response = exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    if isinstance(data, dict) and "detail" in data:
        message = str(data["detail"])
        details = {}
    else:
        message = "Request validation failed."
        details = data if isinstance(data, dict) else {"errors": data}

    raw_code = exc.get_codes() if hasattr(exc, "get_codes") else None
    code = raw_code if isinstance(raw_code, str) else getattr(exc, "default_code", "error")

    response.data = {
        "code": code,
        "message": message,
        "details": details,
        "request_id": get_correlation_id(),
    }
    return response
