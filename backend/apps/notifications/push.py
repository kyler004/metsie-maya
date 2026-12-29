"""Pluggable Web Push delivery adapters (Console, InMemory, pywebpush VAPID)."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Any, Protocol

from django.conf import settings
from pywebpush import WebPushException, webpush

from apps.notifications.retry import execute_with_jittered_retry

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PushDeliveryResult:
    delivered: bool
    provider: str
    status_code: int | None = None
    gone: bool = False
    retryable: bool = False
    error: str = ""


class WebPushProvider(Protocol):
    def send_push(
        self,
        *,
        subscription_info: dict[str, Any],
        payload: dict[str, Any],
        ttl_seconds: int = 3600,
    ) -> PushDeliveryResult: ...


class ConsoleWebPushProvider:
    """Structured logging Web Push stub for local development."""

    def send_push(
        self,
        *,
        subscription_info: dict[str, Any],
        payload: dict[str, Any],
        ttl_seconds: int = 3600,
    ) -> PushDeliveryResult:
        endpoint = str(subscription_info.get("endpoint", ""))
        logger.info(
            "web_push_dispatched",
            extra={
                "provider": "console",
                "endpoint_host": endpoint.split("/", 3)[2] if "://" in endpoint else "unknown",
                "tag": str(payload.get("tag", "")),
                "ttl_seconds": ttl_seconds,
            },
        )
        return PushDeliveryResult(delivered=True, provider="console", status_code=201)


class InMemoryWebPushProvider:
    """Thread-safe in-memory Web Push outbox with status override hooks for pytest."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.messages: list[dict[str, Any]] = []
        self.endpoint_status_overrides: dict[str, int] = {}

    def send_push(
        self,
        *,
        subscription_info: dict[str, Any],
        payload: dict[str, Any],
        ttl_seconds: int = 3600,
    ) -> PushDeliveryResult:
        endpoint = str(subscription_info.get("endpoint", ""))
        status_override = self.endpoint_status_overrides.get(endpoint)
        if status_override is not None:
            if status_override in (404, 410):
                return PushDeliveryResult(
                    delivered=False,
                    provider="memory",
                    status_code=status_override,
                    gone=True,
                    retryable=False,
                    error=f"http_{status_override}",
                )
            if status_override >= 400:
                return PushDeliveryResult(
                    delivered=False,
                    provider="memory",
                    status_code=status_override,
                    gone=False,
                    retryable=status_override == 429 or status_override >= 500,
                    error=f"http_{status_override}",
                )
        with self._lock:
            self.messages.append(
                {
                    "endpoint": endpoint,
                    "payload": payload,
                    "ttl_seconds": ttl_seconds,
                }
            )
        return PushDeliveryResult(delivered=True, provider="memory", status_code=201)

    def clear(self) -> None:
        with self._lock:
            self.messages.clear()
            self.endpoint_status_overrides.clear()


class VapidWebPushProvider:
    """Production VAPID Web Push adapter using pywebpush with 404/410 classification and retries."""

    def __init__(
        self,
        *,
        vapid_private_key: str | None = None,
        vapid_admin_email: str | None = None,
        webpush_fn: Callable[..., Any] = webpush,
        max_attempts: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._vapid_private_key = vapid_private_key
        self._vapid_admin_email = vapid_admin_email
        self._webpush_fn = webpush_fn
        self._max_attempts = max_attempts
        self._sleep_fn = sleep_fn

    def send_push(
        self,
        *,
        subscription_info: dict[str, Any],
        payload: dict[str, Any],
        ttl_seconds: int = 3600,
    ) -> PushDeliveryResult:
        private_key = (
            self._vapid_private_key
            if self._vapid_private_key is not None
            else str(getattr(settings, "VAPID_PRIVATE_KEY", ""))
        )
        admin_email = (
            self._vapid_admin_email
            if self._vapid_admin_email is not None
            else str(getattr(settings, "VAPID_ADMIN_EMAIL", ""))
        )
        if not private_key or not admin_email:
            return PushDeliveryResult(
                delivered=False,
                provider="vapid",
                error="missing_vapid_credentials",
                retryable=False,
            )

        connect_to = float(getattr(settings, "NOTIFICATION_CONNECT_TIMEOUT_SECONDS", 3.0))
        read_to = float(getattr(settings, "NOTIFICATION_READ_TIMEOUT_SECONDS", 8.0))
        max_attempts = self._max_attempts or max(
            1, int(getattr(settings, "NOTIFICATION_MAX_RETRIES", 3))
        )
        data = json.dumps(payload, separators=(",", ":"))
        claims = {"sub": admin_email}

        def _call() -> PushDeliveryResult:
            try:
                resp = self._webpush_fn(
                    subscription_info=subscription_info,
                    data=data,
                    vapid_private_key=private_key,
                    vapid_claims=claims,
                    ttl=int(ttl_seconds),
                    timeout=(connect_to, read_to),
                )
            except WebPushException as exc:
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                if status_code in (404, 410):
                    return PushDeliveryResult(
                        delivered=False,
                        provider="vapid",
                        status_code=int(status_code),
                        gone=True,
                        retryable=False,
                        error=f"http_{status_code}",
                    )
                retryable = status_code is None or status_code == 429 or int(status_code) >= 500
                return PushDeliveryResult(
                    delivered=False,
                    provider="vapid",
                    status_code=int(status_code) if status_code is not None else None,
                    gone=False,
                    retryable=retryable,
                    error=f"http_{status_code}" if status_code is not None else type(exc).__name__,
                )
            except OSError as exc:
                return PushDeliveryResult(
                    delivered=False,
                    provider="vapid",
                    error=type(exc).__name__,
                    retryable=True,
                )

            status_code = getattr(resp, "status_code", 201)
            if status_code in (404, 410):
                return PushDeliveryResult(
                    delivered=False,
                    provider="vapid",
                    status_code=int(status_code),
                    gone=True,
                    retryable=False,
                    error=f"http_{status_code}",
                )
            if status_code >= 400:
                return PushDeliveryResult(
                    delivered=False,
                    provider="vapid",
                    status_code=int(status_code),
                    gone=False,
                    retryable=status_code == 429 or status_code >= 500,
                    error=f"http_{status_code}",
                )
            return PushDeliveryResult(
                delivered=True,
                provider="vapid",
                status_code=int(status_code),
            )

        return execute_with_jittered_retry(
            _call,
            max_attempts=max_attempts,
            should_retry_result=lambda res: res.retryable,
            sleep_fn=self._sleep_fn,
        )


_console_push_provider = ConsoleWebPushProvider()
_memory_push_provider = InMemoryWebPushProvider()
_vapid_push_provider = VapidWebPushProvider()


def get_push_provider() -> WebPushProvider:
    """Resolve the active Web Push adapter from `settings.PUSH_PROVIDER`."""
    provider_name = str(getattr(settings, "PUSH_PROVIDER", "console")).strip().lower()
    if provider_name == "memory":
        return _memory_push_provider
    if provider_name == "console":
        return _console_push_provider
    if provider_name == "vapid":
        return _vapid_push_provider
    raise ValueError(f"Unsupported PUSH_PROVIDER: {provider_name!r}")


def get_in_memory_push_outbox() -> InMemoryWebPushProvider:
    """Expose the in-memory Web Push provider for test assertions."""
    return _memory_push_provider
