"""HS256 JWT minting and validation helpers for access, MFA challenge, and family tokens."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from django.conf import settings
from rest_framework.exceptions import AuthenticationFailed

_ALGORITHM = "HS256"


def _signing_key() -> str:
    return str(settings.JWT_SIGNING_KEY or settings.SECRET_KEY)


def _mint(payload: dict[str, Any], *, ttl_seconds: int) -> str:
    now = datetime.now(tz=UTC)
    claims = {
        **payload,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    return jwt.encode(claims, _signing_key(), algorithm=_ALGORITHM)


def mint_access_token(user) -> str:
    """Mint a short-lived access JWT containing non-PII authorization claims only."""
    payload: dict[str, Any] = {
        "typ": "access",
        "sub": str(user.id),
        "role": user.role,
        "locale": user.preferred_locale,
    }
    if user.hospital_id:
        payload["hospital_id"] = str(user.hospital_id)
    return _mint(payload, ttl_seconds=int(settings.JWT_ACCESS_TTL_SECONDS))


def mint_mfa_challenge_token(user) -> str:
    """Mint a short-lived single-purpose MFA challenge JWT after password verification."""
    return _mint(
        {"typ": "mfa_challenge", "sub": str(user.id)},
        ttl_seconds=int(settings.MFA_CHALLENGE_TTL_SECONDS),
    )


def mint_family_submit_token(phone_bidx: str) -> str:
    """Mint a short-lived proof token after family phone OTP verification."""
    return _mint(
        {"typ": "family_submit", "phone_bidx": phone_bidx},
        ttl_seconds=int(settings.FAMILY_SUBMIT_TTL_SECONDS),
    )


def decode_jwt(token: str, *, expected_type: str) -> dict[str, Any]:
    """Decode and verify signature, expiry, and `typ` claim of a Metsié-Maya JWT."""
    try:
        claims = jwt.decode(
            token,
            _signing_key(),
            algorithms=[_ALGORITHM],
            options={"require": ["exp", "iat", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationFailed("Token has expired.", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationFailed("Invalid authentication token.", code="invalid_token") from exc

    if claims.get("typ") != expected_type:
        raise AuthenticationFailed("Invalid token type.", code="invalid_token_type")
    return claims
