"""Application-layer AES-256-GCM encryption, blind indexing, hashing, and normalization."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_CAMEROON_LOCAL_RE = re.compile(r"^6\d{8}$")
_CAMEROON_COUNTRY_RE = re.compile(r"^237(6\d{8})$")
_STRIP_PHONE_RE = re.compile(r"[\s\-\.\(\)]+")
_NONCE_BYTES = 12
_KEY_BYTES = 32


class CryptoError(Exception):
    """Raised when decryption, key resolution, or pepper configuration fails."""


class SecretKeyProvider(Protocol):
    """Abstraction seam for versioned encryption keys (env locally; KMS/Vault in prod)."""

    def get_active_key(self) -> tuple[str, bytes]: ...

    def get_key(self, version: str) -> bytes: ...

    def get_blind_index_pepper(self) -> bytes: ...


def _decode_key(raw: str, *, label: str) -> bytes:
    if not raw:
        raise CryptoError(f"Missing secret material for {label}.")
    try:
        decoded = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise CryptoError(f"{label} must be valid base64.") from exc
    if len(decoded) != _KEY_BYTES:
        raise CryptoError(f"{label} must decode to exactly {_KEY_BYTES} bytes.")
    return decoded


class EnvSecretKeyProvider:
    """Reads versioned AES-256-GCM keys and blind-index pepper from Django settings."""

    def get_active_key(self) -> tuple[str, bytes]:
        version = str(settings.FIELD_ENCRYPTION_KEY_VERSION).lower()
        return version, self.get_key(version)

    def get_key(self, version: str) -> bytes:
        normalized = version.lower()
        raw = settings.FIELD_ENCRYPTION_KEYS.get(normalized, "")
        if not raw:
            raise CryptoError(f"Unknown encryption key version: {normalized!r}.")
        return _decode_key(raw, label=f"FIELD_ENCRYPTION_KEY_{normalized.upper()}")

    def get_blind_index_pepper(self) -> bytes:
        raw = str(settings.BLIND_INDEX_PEPPER)
        if not raw:
            raise CryptoError("Missing BLIND_INDEX_PEPPER.")
        try:
            decoded = base64.b64decode(raw, validate=True)
            if len(decoded) >= 16:
                return decoded
        except Exception:  # noqa: S110 — allow raw UTF-8 secret peppers when not base64
            pass
        encoded = raw.encode("utf-8")
        if len(encoded) < 16:
            raise CryptoError("BLIND_INDEX_PEPPER must be at least 16 bytes.")
        return encoded


_default_provider = EnvSecretKeyProvider()


def encrypt_value(
    plaintext: str,
    *,
    aad: str = "",
    provider: SecretKeyProvider | None = None,
) -> str:
    """Encrypt a UTF-8 string using AES-256-GCM and return `<version>:<b64(nonce+ct)>`."""
    kp = provider or _default_provider
    version, key = kp.get_active_key()
    nonce = os.urandom(_NONCE_BYTES)
    associated = aad.encode("utf-8") if aad else None
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), associated)
    payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{version}:{payload}"


def decrypt_value(
    token: str,
    *,
    aad: str = "",
    provider: SecretKeyProvider | None = None,
) -> str:
    """Decrypt a version-prefixed AES-256-GCM ciphertext produced by `encrypt_value`."""
    if not token or ":" not in token:
        raise CryptoError("Invalid ciphertext envelope format.")
    version, payload = token.split(":", 1)
    if not version or not payload:
        raise CryptoError("Invalid ciphertext envelope format.")

    kp = provider or _default_provider
    key = kp.get_key(version)
    try:
        raw = base64.urlsafe_b64decode(payload.encode("ascii"))
    except Exception as exc:
        raise CryptoError("Ciphertext payload is not valid urlsafe base64.") from exc

    if len(raw) <= _NONCE_BYTES:
        raise CryptoError("Ciphertext payload is truncated.")

    nonce, ciphertext = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
    associated = aad.encode("utf-8") if aad else None
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, associated)
    except InvalidTag as exc:
        raise CryptoError("Ciphertext authentication failed.") from exc
    return plaintext.decode("utf-8")


def needs_reencryption(token: str, *, provider: SecretKeyProvider | None = None) -> bool:
    """Return True if a stored ciphertext uses an older key version than the active key."""
    if not token or ":" not in token:
        return True
    version, _ = token.split(":", 1)
    kp = provider or _default_provider
    active_version, _ = kp.get_active_key()
    return version.lower() != active_version.lower()


def blind_index(
    normalized_value: str,
    *,
    purpose: str,
    provider: SecretKeyProvider | None = None,
) -> str:
    """Compute a deterministic HMAC-SHA256 blind index domain-separated by purpose."""
    kp = provider or _default_provider
    pepper = kp.get_blind_index_pepper()
    msg = f"{purpose}:{normalized_value}".encode()
    return hmac.new(pepper, msg, hashlib.sha256).hexdigest()


def hash_token_sha256(raw: str) -> str:
    """Compute a SHA-256 hex digest for high-entropy opaque tokens."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_otp_code(
    code: str,
    *,
    challenge_id: str,
    provider: SecretKeyProvider | None = None,
) -> str:
    """Compute an HMAC-SHA256 digest of a short OTP code scoped to its challenge ID."""
    kp = provider or _default_provider
    pepper = kp.get_blind_index_pepper()
    msg = f"otp:{challenge_id}:{code.strip()}".encode()
    return hmac.new(pepper, msg, hashlib.sha256).hexdigest()


_CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CHECKIN_CODE_LEN = 8
_CHECKIN_STRIP_RE = re.compile(r"[\s\-]+")


def normalize_checkin_code(raw: str) -> str:
    """Canonicalize an 8-char Crockford Base32 check-in code (strips dashes/spaces, uppercase)."""
    cleaned = _CHECKIN_STRIP_RE.sub("", raw.strip()).upper()
    return cleaned.replace("O", "0").replace("I", "1").replace("L", "1")


def generate_checkin_code() -> str:
    """Generate an 8-character Crockford Base32 one-time check-in PIN formatted as XXXX-XXXX."""
    chars = "".join(secrets.choice(_CROCKFORD_ALPHABET) for _ in range(_CHECKIN_CODE_LEN))
    return f"{chars[:4]}-{chars[4:]}"


def hash_checkin_code(
    code: str,
    *,
    request_id: str,
    provider: SecretKeyProvider | None = None,
) -> str:
    """Compute an HMAC-SHA256 digest of a canonicalized check-in code scoped to its request."""
    canonical = normalize_checkin_code(code)
    kp = provider or _default_provider
    pepper = kp.get_blind_index_pepper()
    msg = f"checkin:{request_id}:{canonical}".encode()
    return hmac.new(pepper, msg, hashlib.sha256).hexdigest()


def hash_ip(ip_address: str, *, provider: SecretKeyProvider | None = None) -> str:
    """Compute a truncated HMAC-SHA256 digest of a client IP (never stores raw IP)."""
    if not ip_address:
        return ""
    return blind_index(ip_address.strip(), purpose="ip", provider=provider)[:32]


def normalize_phone_e164(raw: str) -> str:
    """Normalize phone numbers (including Cameroon 9-digit mobile numbers) to E.164."""
    cleaned = _STRIP_PHONE_RE.sub("", raw.strip())
    if _CAMEROON_LOCAL_RE.match(cleaned):
        return f"+237{cleaned}"
    match_cm = _CAMEROON_COUNTRY_RE.match(cleaned)
    if match_cm:
        return f"+237{match_cm.group(1)}"
    if not _E164_RE.match(cleaned):
        raise ValueError("Invalid phone number format.")
    return cleaned


def normalize_email(raw: str) -> str:
    """Normalize and minimally validate an email address."""
    normalized = raw.strip().lower()
    if normalized.count("@") != 1:
        raise ValueError("Invalid email address format.")
    local, domain = normalized.split("@", 1)
    if (
        not local
        or not domain
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
    ):
        raise ValueError("Invalid email address format.")
    return normalized


def mask_phone(e164: str) -> str:
    """Mask a phone number leaving only prefix and last 3 digits visible."""
    if len(e164) <= 6:
        return "***"
    return f"{e164[:4]}{'*' * (len(e164) - 7)}{e164[-3:]}"


def mask_email(email: str) -> str:
    """Mask an email address leaving only the first character of the local part and domain."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:1] if local else "*"
    return f"{prefix}***@{domain}"
