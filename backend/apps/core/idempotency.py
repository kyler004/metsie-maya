"""Encrypted PostgreSQL-backed idempotency store for retry-safe write endpoints."""

from __future__ import annotations

import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from apps.core.crypto import blind_index, decrypt_value, encrypt_value, hash_token_sha256
from apps.core.models import IdempotencyRecord

IDEMPOTENCY_HEADER = "Idempotency-Key"
MAX_IDEMPOTENCY_KEY_LEN = 128
DEFAULT_IDEMPOTENCY_TTL_HOURS = 24


class IdempotencyConflictError(APIException):
    """Raised when an Idempotency-Key is reused with a different request payload."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "idempotency_key_conflict"
    default_detail = "Idempotency-Key was already used with a different request payload."


def extract_idempotency_key(request) -> str | None:
    """Read and validate the optional Idempotency-Key header."""
    raw = str(request.headers.get(IDEMPOTENCY_HEADER, "")).strip()
    if not raw:
        return None
    if len(raw) > MAX_IDEMPOTENCY_KEY_LEN:
        raise ValidationError(
            {IDEMPOTENCY_HEADER: f"Must be at most {MAX_IDEMPOTENCY_KEY_LEN} characters."}
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ValidationError({IDEMPOTENCY_HEADER: "Must not contain control characters."})
    return raw


def compute_request_hash(payload: Any) -> str:
    """Compute a deterministic SHA-256 digest of a canonical JSON payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hash_token_sha256(canonical)


def _key_hash(*, scope: str, raw_key: str) -> str:
    return blind_index(f"{scope}:{raw_key}", purpose="idempotency")


def lookup_idempotent_response(
    *,
    scope: str,
    raw_key: str,
    request_hash: str,
    now: datetime | None = None,
) -> tuple[int, Any] | None:
    """Return a cached (status, body) response for (scope, key), or None if absent/expired."""
    current = now or datetime.now(tz=UTC)
    key_digest = _key_hash(scope=scope, raw_key=raw_key)
    record = IdempotencyRecord.objects.filter(scope=scope, key_hash=key_digest).first()
    if record is None:
        return None
    if record.expires_at <= current:
        record.delete()
        return None
    if not hmac.compare_digest(record.request_hash, request_hash):
        raise IdempotencyConflictError()
    plaintext = decrypt_value(record.response_body_enc, aad=f"idempotency:{scope}")
    return record.response_status, json.loads(plaintext)


def store_idempotent_response(
    *,
    scope: str,
    raw_key: str,
    request_hash: str,
    response_status: int,
    response_body: Any,
    ttl_hours: int = DEFAULT_IDEMPOTENCY_TTL_HOURS,
    now: datetime | None = None,
) -> tuple[int, Any]:
    """Persist an encrypted response for (scope, key) idempotently using get_or_create."""
    current = now or datetime.now(tz=UTC)
    key_digest = _key_hash(scope=scope, raw_key=raw_key)
    encoded = json.dumps(response_body, separators=(",", ":"), default=str)
    encrypted = encrypt_value(encoded, aad=f"idempotency:{scope}")

    record, created = IdempotencyRecord.objects.get_or_create(
        scope=scope,
        key_hash=key_digest,
        defaults={
            "request_hash": request_hash,
            "response_status": int(response_status),
            "response_body_enc": encrypted,
            "expires_at": current + timedelta(hours=ttl_hours),
        },
    )
    if created:
        return int(response_status), json.loads(encoded)
    if not hmac.compare_digest(record.request_hash, request_hash):
        raise IdempotencyConflictError()
    plaintext = decrypt_value(record.response_body_enc, aad=f"idempotency:{scope}")
    return record.response_status, json.loads(plaintext)
