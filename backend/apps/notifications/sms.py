"""Pluggable SMS delivery seam (Console for dev, InMemory for tests, gateway drop-in later)."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SMSDeliveryResult:
    delivered: bool
    provider: str
    message_id: str
    error: str = ""


class SMSProvider(Protocol):
    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult: ...


def _mask_tail(e164: str) -> str:
    return f"***{e164[-4:]}" if len(e164) >= 4 else "****"


class ConsoleSMSProvider:
    """Structured logging SMS stub. Never logs message body outside DEBUG mode."""

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        msg_id = f"console-{uuid.uuid4().hex[:12]}"
        logger.info(
            "sms_dispatched",
            extra={
                "provider": "console",
                "recipient_tail": _mask_tail(to_e164),
                "idempotency_key": idempotency_key,
                "message_id": msg_id,
            },
        )
        if settings.DEBUG:
            logger.debug(
                "sms_dev_preview",
                extra={"recipient_tail": _mask_tail(to_e164), "body": body},
            )
        return SMSDeliveryResult(delivered=True, provider="console", message_id=msg_id)


class InMemorySMSProvider:
    """Thread-safe in-memory SMS outbox for deterministic pytest runs."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.messages: list[dict[str, str]] = []

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        msg_id = f"mem-{uuid.uuid4().hex[:12]}"
        with self._lock:
            self.messages.append(
                {
                    "message_id": msg_id,
                    "to_e164": to_e164,
                    "body": body,
                    "idempotency_key": idempotency_key,
                }
            )
        return SMSDeliveryResult(delivered=True, provider="memory", message_id=msg_id)

    def clear(self) -> None:
        with self._lock:
            self.messages.clear()


_console_provider = ConsoleSMSProvider()
_memory_provider = InMemorySMSProvider()


def get_sms_provider() -> SMSProvider:
    """Resolve the active SMS adapter from `settings.SMS_PROVIDER`."""
    provider_name = str(getattr(settings, "SMS_PROVIDER", "console")).strip().lower()
    if provider_name == "memory":
        return _memory_provider
    if provider_name == "console":
        return _console_provider
    raise ValueError(f"Unsupported SMS_PROVIDER: {provider_name!r}")


def get_in_memory_sms_outbox() -> InMemorySMSProvider:
    """Expose the in-memory SMS provider for test assertions."""
    return _memory_provider
