"""Pluggable SMS delivery adapters (Console, InMemory, Africa's Talking, Twilio, Orange CM)."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Protocol
from urllib.parse import quote

import httpx
from django.conf import settings

from apps.notifications.retry import execute_with_jittered_retry

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SMSDeliveryResult:
    delivered: bool
    provider: str
    message_id: str
    error: str = ""
    retryable: bool = False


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


def _http_timeout() -> httpx.Timeout:
    connect = float(getattr(settings, "NOTIFICATION_CONNECT_TIMEOUT_SECONDS", 3.0))
    read = float(getattr(settings, "NOTIFICATION_READ_TIMEOUT_SECONDS", 8.0))
    return httpx.Timeout(connect=connect, read=read, write=read, pool=connect)


def _max_retries() -> int:
    return max(1, int(getattr(settings, "NOTIFICATION_MAX_RETRIES", 3)))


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
        self.fail_recipients: set[str] = set()

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        if to_e164 in self.fail_recipients:
            return SMSDeliveryResult(
                delivered=False,
                provider="memory",
                message_id="",
                error="simulated_failure",
                retryable=False,
            )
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
            self.fail_recipients.clear()


class AfricasTalkingSMSProvider:
    """Africa's Talking REST SMS adapter with strict timeouts and jittered retries."""

    PROD_URL = "https://api.africastalking.com/version1/messaging"
    SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"

    def __init__(
        self,
        *,
        username: str | None = None,
        api_key: str | None = None,
        sender_id: str | None = None,
        sandbox: bool | None = None,
        client: httpx.Client | None = None,
        max_attempts: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.username = username if username is not None else settings.AFRICASTALKING_USERNAME
        self.api_key = api_key if api_key is not None else settings.AFRICASTALKING_API_KEY
        self.sender_id = sender_id if sender_id is not None else settings.AFRICASTALKING_SENDER_ID
        self.sandbox = (
            bool(sandbox) if sandbox is not None else bool(settings.AFRICASTALKING_SANDBOX)
        )
        self._client = client
        self._max_attempts = max_attempts
        self._sleep_fn = sleep_fn

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        if not self.username or not self.api_key:
            return SMSDeliveryResult(
                delivered=False,
                provider="africastalking",
                message_id="",
                error="missing_credentials",
                retryable=False,
            )

        url = self.SANDBOX_URL if self.sandbox else self.PROD_URL
        data = {
            "username": self.username,
            "to": to_e164,
            "message": body,
        }
        if self.sender_id:
            data["from"] = self.sender_id
        headers = {
            "apiKey": self.api_key,
            "Accept": "application/json",
            "Idempotency-Key": idempotency_key[:120],
        }

        def _call(http_client: httpx.Client) -> SMSDeliveryResult:
            try:
                resp = http_client.post(url, data=data, headers=headers)
            except httpx.HTTPError as exc:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="africastalking",
                    message_id="",
                    error=type(exc).__name__,
                    retryable=True,
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="africastalking",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=True,
                )
            if resp.status_code >= 400:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="africastalking",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=False,
                )
            payload = resp.json() if resp.content else {}
            recipients = payload.get("SMSMessageData", {}).get("Recipients", [])
            msg_id = str(recipients[0].get("messageId", "")) if recipients else ""
            status_code = int(recipients[0].get("statusCode", 101)) if recipients else 101
            delivered = 100 <= status_code <= 102
            return SMSDeliveryResult(
                delivered=delivered,
                provider="africastalking",
                message_id=msg_id,
                error="" if delivered else f"gateway_{status_code}",
                retryable=False,
            )

        def _run_with_client(http_client: httpx.Client) -> SMSDeliveryResult:
            return execute_with_jittered_retry(
                lambda: _call(http_client),
                max_attempts=self._max_attempts or _max_retries(),
                should_retry_result=lambda res: res.retryable,
                sleep_fn=self._sleep_fn,
            )

        if self._client is not None:
            result = _run_with_client(self._client)
        else:
            with httpx.Client(timeout=_http_timeout()) as http_client:
                result = _run_with_client(http_client)

        logger.info(
            "sms_gateway_result",
            extra={
                "provider": "africastalking",
                "recipient_tail": _mask_tail(to_e164),
                "delivered": result.delivered,
                "error": result.error,
                "idempotency_key": idempotency_key,
            },
        )
        return result


class TwilioSMSProvider:
    """Twilio REST Messages adapter with strict timeouts and jittered retries."""

    API_BASE = "https://api.twilio.com/2010-04-01"

    def __init__(
        self,
        *,
        account_sid: str | None = None,
        auth_token: str | None = None,
        from_number: str | None = None,
        client: httpx.Client | None = None,
        max_attempts: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.account_sid = account_sid if account_sid is not None else settings.TWILIO_ACCOUNT_SID
        self.auth_token = auth_token if auth_token is not None else settings.TWILIO_AUTH_TOKEN
        self.from_number = from_number if from_number is not None else settings.TWILIO_FROM_NUMBER
        self._client = client
        self._max_attempts = max_attempts
        self._sleep_fn = sleep_fn

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        if not self.account_sid or not self.auth_token or not self.from_number:
            return SMSDeliveryResult(
                delivered=False,
                provider="twilio",
                message_id="",
                error="missing_credentials",
                retryable=False,
            )

        url = f"{self.API_BASE}/Accounts/{self.account_sid}/Messages.json"
        data = {
            "From": self.from_number,
            "To": to_e164,
            "Body": body,
        }

        def _call(http_client: httpx.Client) -> SMSDeliveryResult:
            try:
                resp = http_client.post(
                    url,
                    data=data,
                    auth=(self.account_sid, self.auth_token),
                )
            except httpx.HTTPError as exc:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="twilio",
                    message_id="",
                    error=type(exc).__name__,
                    retryable=True,
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="twilio",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=True,
                )
            if resp.status_code >= 400:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="twilio",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=False,
                )
            payload = resp.json() if resp.content else {}
            return SMSDeliveryResult(
                delivered=True,
                provider="twilio",
                message_id=str(payload.get("sid", "")),
            )

        def _run_with_client(http_client: httpx.Client) -> SMSDeliveryResult:
            return execute_with_jittered_retry(
                lambda: _call(http_client),
                max_attempts=self._max_attempts or _max_retries(),
                should_retry_result=lambda res: res.retryable,
                sleep_fn=self._sleep_fn,
            )

        if self._client is not None:
            result = _run_with_client(self._client)
        else:
            with httpx.Client(timeout=_http_timeout()) as http_client:
                result = _run_with_client(http_client)

        logger.info(
            "sms_gateway_result",
            extra={
                "provider": "twilio",
                "recipient_tail": _mask_tail(to_e164),
                "delivered": result.delivered,
                "error": result.error,
                "idempotency_key": idempotency_key,
            },
        )
        return result


class OrangeCameroonSMSProvider:
    """Orange Cameroun SMS API adapter with OAuth2 token caching and jittered retries."""

    TOKEN_URL = "https://api.orange.com/oauth/v3/token"  # noqa: S105 — public OAuth2 URL
    SMS_BASE_URL = "https://api.orange.com/smsmessaging/v1/outbound"

    def __init__(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        sender_address: str | None = None,
        sender_name: str | None = None,
        client: httpx.Client | None = None,
        max_attempts: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client_id = client_id if client_id is not None else settings.ORANGE_CM_CLIENT_ID
        self.client_secret = (
            client_secret if client_secret is not None else settings.ORANGE_CM_CLIENT_SECRET
        )
        self.sender_address = (
            sender_address if sender_address is not None else settings.ORANGE_CM_SENDER_ADDRESS
        )
        self.sender_name = (
            sender_name if sender_name is not None else settings.ORANGE_CM_SENDER_NAME
        )
        self._client = client
        self._max_attempts = max_attempts
        self._sleep_fn = sleep_fn
        self._token_lock = Lock()
        self._access_token: str = ""
        self._token_expires_at: float = 0.0

    def _get_token(self, http_client: httpx.Client, *, force_refresh: bool = False) -> str:
        with self._token_lock:
            now = time.monotonic()
            if not force_refresh and self._access_token and now < self._token_expires_at:
                return self._access_token
            resp = http_client.post(
                self.TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(self.client_id, self.client_secret),
                headers={"Accept": "application/json"},
            )
            resp.raise_for_status()
            payload = resp.json()
            token = str(payload.get("access_token", ""))
            expires_in = max(60, int(payload.get("expires_in", 3600)) - 30)
            self._access_token = token
            self._token_expires_at = now + expires_in
            return token

    def send_sms(
        self,
        *,
        to_e164: str,
        body: str,
        idempotency_key: str,
    ) -> SMSDeliveryResult:
        if not self.client_id or not self.client_secret or not self.sender_address:
            return SMSDeliveryResult(
                delivered=False,
                provider="orange_cm",
                message_id="",
                error="missing_credentials",
                retryable=False,
            )

        encoded_sender = quote(self.sender_address, safe="")
        url = f"{self.SMS_BASE_URL}/{encoded_sender}/requests"
        body_json = {
            "outboundSMSMessageRequest": {
                "address": f"tel:{to_e164}",
                "senderAddress": self.sender_address,
                "senderName": self.sender_name,
                "outboundSMSTextMessage": {"message": body},
            }
        }

        def _call(http_client: httpx.Client) -> SMSDeliveryResult:
            try:
                token = self._get_token(http_client)
                resp = http_client.post(
                    url,
                    json=body_json,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                )
                if resp.status_code == 401:
                    token = self._get_token(http_client, force_refresh=True)
                    resp = http_client.post(
                        url,
                        json=body_json,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Accept": "application/json",
                        },
                    )
            except httpx.HTTPError as exc:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="orange_cm",
                    message_id="",
                    error=type(exc).__name__,
                    retryable=True,
                )

            if resp.status_code == 429 or resp.status_code >= 500:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="orange_cm",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=True,
                )
            if resp.status_code >= 400:
                return SMSDeliveryResult(
                    delivered=False,
                    provider="orange_cm",
                    message_id="",
                    error=f"http_{resp.status_code}",
                    retryable=False,
                )
            payload = resp.json() if resp.content else {}
            req_data = payload.get("outboundSMSMessageRequest", {})
            msg_id = str(req_data.get("resourceURL", "")) or uuid.uuid4().hex[:12]
            return SMSDeliveryResult(delivered=True, provider="orange_cm", message_id=msg_id)

        def _run_with_client(http_client: httpx.Client) -> SMSDeliveryResult:
            return execute_with_jittered_retry(
                lambda: _call(http_client),
                max_attempts=self._max_attempts or _max_retries(),
                should_retry_result=lambda res: res.retryable,
                sleep_fn=self._sleep_fn,
            )

        if self._client is not None:
            result = _run_with_client(self._client)
        else:
            with httpx.Client(timeout=_http_timeout()) as http_client:
                result = _run_with_client(http_client)

        logger.info(
            "sms_gateway_result",
            extra={
                "provider": "orange_cm",
                "recipient_tail": _mask_tail(to_e164),
                "delivered": result.delivered,
                "error": result.error,
                "idempotency_key": idempotency_key,
            },
        )
        return result


_console_provider = ConsoleSMSProvider()
_memory_provider = InMemorySMSProvider()
_africastalking_provider = AfricasTalkingSMSProvider()
_twilio_provider = TwilioSMSProvider()
_orange_cm_provider = OrangeCameroonSMSProvider()


def get_sms_provider() -> SMSProvider:
    """Resolve the active SMS adapter from `settings.SMS_PROVIDER`."""
    provider_name = str(getattr(settings, "SMS_PROVIDER", "console")).strip().lower()
    if provider_name == "memory":
        return _memory_provider
    if provider_name == "console":
        return _console_provider
    if provider_name == "africastalking":
        return _africastalking_provider
    if provider_name == "twilio":
        return _twilio_provider
    if provider_name == "orange_cm":
        return _orange_cm_provider
    raise ValueError(f"Unsupported SMS_PROVIDER: {provider_name!r}")


def get_in_memory_sms_outbox() -> InMemorySMSProvider:
    """Expose the in-memory SMS provider for test assertions."""
    return _memory_provider
