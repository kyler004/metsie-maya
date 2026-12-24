"""Structured logging filters ensuring PII-free correlation tracing."""

from __future__ import annotations

import logging

from apps.core.middleware import get_correlation_id


class CorrelationIdFilter(logging.Filter):
    """Injects the current request's correlation_id into log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        return True
