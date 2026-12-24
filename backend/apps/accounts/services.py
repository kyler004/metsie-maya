"""Domain services for OTP auth, Argon2id staff login, refresh rotation, and TOTP MFA."""

from __future__ import annotations

import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pyotp
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts.models import (
    LocaleChoice,
    OtpChallenge,
    OtpPurpose,
    RefreshToken,
    User,
    UserRole,
)
from apps.accounts.tokens import decode_jwt, mint_access_token, mint_mfa_challenge_token
from apps.core.audit import record_audit_event
from apps.core.crypto import (
    blind_index,
    encrypt_value,
    hash_otp_code,
    hash_token_sha256,
    normalize_email,
    normalize_phone_e164,
)
from apps.core.ratelimit import enforce_rate_limit, get_rate_limiter
from apps.notifications.sms import get_sms_provider

# Precomputed dummy password hash so missing-user logins do comparable work.
_DUMMY_PASSWORD_HASH = make_password("dummy-constant-time-check-value-only")


@dataclass(frozen=True)
class OtpRequestResult:
    challenge_id: uuid.UUID
    expires_in_seconds: int


@dataclass(frozen=True)
class SessionResult:
    user: User
    access_token: str
    refresh_token: str | None
    expires_in_seconds: int


@dataclass(frozen=True)
class LoginResult:
    mfa_required: bool
    mfa_challenge_token: str | None = None
    session: SessionResult | None = None


def _new_refresh_token(
    user: User, *, family_id: uuid.UUID | None = None
) -> tuple[RefreshToken, str]:
    raw = secrets.token_urlsafe(48)
    now = datetime.now(tz=UTC)
    obj = RefreshToken.objects.create(
        user=user,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_token_sha256(raw),
        expires_at=now + timedelta(days=int(settings.REFRESH_TOKEN_TTL_DAYS)),
    )
    return obj, raw


def _format_otp_sms(code: str, locale: str) -> str:
    minutes = max(1, int(settings.OTP_TTL_SECONDS) // 60)
    if locale == LocaleChoice.EN:
        return f"[Metsié-Maya] Your verification code is {code}. Valid for {minutes} min."
    return f"[Metsié-Maya] Votre code de vérification est {code}. Valide {minutes} min."


def request_donor_otp(
    raw_phone: str,
    *,
    locale: str = LocaleChoice.FR,
    ip_hash: str = "",
) -> OtpRequestResult:
    """Create a short-lived hashed OTP challenge and send SMS outside the DB transaction."""
    normalized_phone = normalize_phone_e164(raw_phone)
    phone_bidx = blind_index(normalized_phone, purpose="phone")
    resolved_locale = locale if locale in {LocaleChoice.FR, LocaleChoice.EN} else LocaleChoice.FR

    enforce_rate_limit(f"otp_req:phone:{phone_bidx}", limit=3, window_seconds=600)
    if ip_hash:
        enforce_rate_limit(f"otp_req:ip:{ip_hash}", limit=10, window_seconds=600)

    ttl = int(settings.OTP_TTL_SECONDS)
    now = datetime.now(tz=UTC)
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = uuid.uuid4()

    with transaction.atomic():
        challenge = OtpChallenge.objects.create(
            id=challenge_id,
            phone_bidx=phone_bidx,
            purpose=OtpPurpose.DONOR_LOGIN,
            code_hash=hash_otp_code(code, challenge_id=str(challenge_id)),
            max_attempts=int(settings.OTP_MAX_ATTEMPTS),
            expires_at=now + timedelta(seconds=ttl),
        )
        record_audit_event(
            action="auth.otp.requested",
            target_type="otp_challenge",
            target_id=str(challenge.id),
            metadata={
                "purpose": OtpPurpose.DONOR_LOGIN,
                "locale": resolved_locale,
                "channel": "sms",
            },
            ip_hash=ip_hash,
        )

    # Dispatch SMS strictly outside the database transaction.
    get_sms_provider().send_sms(
        to_e164=normalized_phone,
        body=_format_otp_sms(code, resolved_locale),
        idempotency_key=f"otp:{challenge_id}",
    )
    return OtpRequestResult(challenge_id=challenge_id, expires_in_seconds=ttl)


def verify_donor_otp(
    *,
    challenge_id: uuid.UUID,
    raw_phone: str,
    code: str,
    display_name: str = "",
    preferred_locale: str = LocaleChoice.FR,
    ip_hash: str = "",
) -> SessionResult:
    """Verify a donor OTP challenge while committing failed attempt counts on mismatch."""
    if ip_hash:
        enforce_rate_limit(f"otp_ver:ip:{ip_hash}", limit=15, window_seconds=600)

    normalized_phone = normalize_phone_e164(raw_phone)
    phone_bidx = blind_index(normalized_phone, purpose="phone")
    resolved_locale = (
        preferred_locale
        if preferred_locale in {LocaleChoice.FR, LocaleChoice.EN}
        else LocaleChoice.FR
    )
    now = datetime.now(tz=UTC)

    error_exc: AuthenticationFailed | None = None
    session: SessionResult | None = None

    with transaction.atomic():
        challenge = (
            OtpChallenge.objects.select_for_update()
            .filter(id=challenge_id, purpose=OtpPurpose.DONOR_LOGIN)
            .first()
        )
        if challenge is None or not hmac.compare_digest(challenge.phone_bidx, phone_bidx):
            error_exc = AuthenticationFailed("Invalid verification code.", code="otp_invalid")
        elif challenge.consumed_at is not None:
            error_exc = AuthenticationFailed("Verification code already used.", code="otp_consumed")
        elif challenge.expires_at <= now:
            error_exc = AuthenticationFailed("Verification code expired.", code="otp_expired")
        elif challenge.attempts >= challenge.max_attempts:
            error_exc = AuthenticationFailed("Too many invalid attempts.", code="otp_locked")
        else:
            expected_hash = hash_otp_code(code, challenge_id=str(challenge.id))
            if not hmac.compare_digest(challenge.code_hash, expected_hash):
                challenge.attempts += 1
                challenge.save(update_fields=["attempts"])
                record_audit_event(
                    action="auth.otp.failed",
                    target_type="otp_challenge",
                    target_id=str(challenge.id),
                    metadata={"purpose": OtpPurpose.DONOR_LOGIN, "attempts": challenge.attempts},
                    ip_hash=ip_hash,
                )
                if challenge.attempts >= challenge.max_attempts:
                    error_exc = AuthenticationFailed(
                        "Too many invalid attempts.", code="otp_locked"
                    )
                else:
                    error_exc = AuthenticationFailed(
                        "Invalid verification code.", code="otp_invalid"
                    )
            else:
                challenge.consumed_at = now
                challenge.save(update_fields=["consumed_at"])

                user = User.objects.filter(phone_bidx=phone_bidx).first()
                if user is None:
                    user = User.objects.create(
                        role=UserRole.DONOR,
                        display_name=display_name[:120],
                        preferred_locale=resolved_locale,
                        phone_enc=encrypt_value(normalized_phone, aad="users.phone"),
                        phone_bidx=phone_bidx,
                        is_staff=False,
                        is_superuser=False,
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
                elif (
                    user.role != UserRole.DONOR or not user.is_active or user.deleted_at is not None
                ):
                    error_exc = AuthenticationFailed("Account is not eligible for OTP login.")

                if error_exc is None and user is not None:
                    access_token = mint_access_token(user)
                    _rt_obj, raw_refresh = _new_refresh_token(user)
                    record_audit_event(
                        action="auth.otp.verified",
                        actor=user,
                        target_type="user",
                        target_id=str(user.id),
                        metadata={"purpose": OtpPurpose.DONOR_LOGIN, "outcome": "ok"},
                        ip_hash=ip_hash,
                    )
                    session = SessionResult(
                        user=user,
                        access_token=access_token,
                        refresh_token=raw_refresh,
                        expires_in_seconds=int(settings.JWT_ACCESS_TTL_SECONDS),
                    )

    if error_exc is not None:
        raise error_exc
    assert session is not None
    return session


def login_staff_or_admin(raw_email: str, password: str, *, ip_hash: str = "") -> LoginResult:
    """Authenticate hospital staff or platform admin using Argon2id + lockout rate limiting."""
    if ip_hash:
        enforce_rate_limit(f"login:ip:{ip_hash}", limit=20, window_seconds=900)

    normalized_email = normalize_email(raw_email)
    email_bidx = blind_index(normalized_email, purpose="email")
    fail_key = f"login_fail:acct:{email_bidx}"

    limiter = get_rate_limiter()
    lock_state = limiter.check_only(fail_key, limit=5, window_seconds=900)
    if not lock_state.allowed:
        from rest_framework.exceptions import Throttled

        raise Throttled(wait=lock_state.retry_after_seconds)

    user = User.objects.filter(
        email_bidx=email_bidx,
        role__in=[UserRole.HOSPITAL_STAFF, UserRole.PLATFORM_ADMIN],
    ).first()

    if user is None:
        check_password(password, _DUMMY_PASSWORD_HASH)
        limiter.check_and_increment(fail_key, limit=5, window_seconds=900)
        record_audit_event(
            action="auth.login.failed",
            target_type="user",
            metadata={"reason": "invalid_credentials"},
            ip_hash=ip_hash,
        )
        raise AuthenticationFailed("Invalid email or password.", code="invalid_credentials")

    valid_password = user.check_password(password)
    if not valid_password or not user.is_active or user.deleted_at is not None:
        limiter.check_and_increment(fail_key, limit=5, window_seconds=900)
        record_audit_event(
            action="auth.login.failed",
            actor_id=user.id,
            actor_role=user.role,
            hospital_id=user.hospital_id,
            target_type="user",
            target_id=str(user.id),
            metadata={
                "reason": "invalid_credentials" if not valid_password else "account_inactive"
            },
            ip_hash=ip_hash,
        )
        raise AuthenticationFailed("Invalid email or password.", code="invalid_credentials")

    if user.mfa_enabled:
        record_audit_event(
            action="auth.login.mfa_challenge_issued",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"mfa_required": True},
            ip_hash=ip_hash,
        )
        return LoginResult(
            mfa_required=True,
            mfa_challenge_token=mint_mfa_challenge_token(user),
        )

    with transaction.atomic():
        access_token = mint_access_token(user)
        _rt_obj, raw_refresh = _new_refresh_token(user)
        record_audit_event(
            action="auth.login.succeeded",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"mfa_required": False, "outcome": "ok"},
            ip_hash=ip_hash,
        )

    return LoginResult(
        mfa_required=False,
        session=SessionResult(
            user=user,
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in_seconds=int(settings.JWT_ACCESS_TTL_SECONDS),
        ),
    )


def rotate_refresh_token(raw_token: str, *, ip_hash: str = "") -> SessionResult:
    """Rotate refresh token with SELECT FOR UPDATE, 15s multi-tab grace window, and reuse revoke."""
    if ip_hash:
        enforce_rate_limit(f"refresh:ip:{ip_hash}", limit=30, window_seconds=300)

    if not raw_token:
        raise AuthenticationFailed("Refresh token missing.", code="refresh_missing")

    token_hash = hash_token_sha256(raw_token)
    now = datetime.now(tz=UTC)
    grace = timedelta(seconds=int(settings.REFRESH_GRACE_WINDOW_SECONDS))

    error_exc: AuthenticationFailed | None = None
    session: SessionResult | None = None

    with transaction.atomic():
        token_obj = (
            RefreshToken.objects.select_for_update()
            .select_related("user")
            .filter(token_hash=token_hash)
            .first()
        )
        if token_obj is None:
            error_exc = AuthenticationFailed("Invalid refresh token.", code="refresh_invalid")
        elif token_obj.revoked_at is not None or token_obj.expires_at <= now:
            error_exc = AuthenticationFailed(
                "Refresh token expired or revoked.", code="refresh_revoked"
            )
        elif not token_obj.user.is_active or token_obj.user.deleted_at is not None:
            error_exc = AuthenticationFailed("User account unavailable.", code="user_inactive")
        elif token_obj.rotated_at is None:
            new_obj, new_raw = _new_refresh_token(token_obj.user, family_id=token_obj.family_id)
            token_obj.rotated_at = now
            token_obj.replaced_by = new_obj
            token_obj.save(update_fields=["rotated_at", "replaced_by"])
            record_audit_event(
                action="auth.token.refreshed",
                actor=token_obj.user,
                target_type="refresh_token",
                target_id=str(new_obj.id),
                metadata={"outcome": "rotated"},
                ip_hash=ip_hash,
            )
            session = SessionResult(
                user=token_obj.user,
                access_token=mint_access_token(token_obj.user),
                refresh_token=new_raw,
                expires_in_seconds=int(settings.JWT_ACCESS_TTL_SECONDS),
            )
        elif now - token_obj.rotated_at <= grace:
            # Multi-tab concurrent refresh grace path: issue a fresh access JWT without revoking.
            session = SessionResult(
                user=token_obj.user,
                access_token=mint_access_token(token_obj.user),
                refresh_token=None,
                expires_in_seconds=int(settings.JWT_ACCESS_TTL_SECONDS),
            )
        else:
            # Post-grace reuse detected: revoke the entire token family and commit before raising.
            RefreshToken.objects.filter(
                family_id=token_obj.family_id,
                revoked_at__isnull=True,
            ).update(revoked_at=now)
            record_audit_event(
                action="auth.token.reuse_detected",
                actor=token_obj.user,
                target_type="refresh_token_family",
                target_id=str(token_obj.family_id),
                metadata={"family_revoked": True},
                ip_hash=ip_hash,
            )
            error_exc = AuthenticationFailed(
                "Refresh token reuse detected; session revoked.",
                code="token_reuse_detected",
            )

    if error_exc is not None:
        raise error_exc
    assert session is not None
    return session


def logout_session(raw_token: str | None, *, user=None, ip_hash: str = "") -> None:
    """Revoke the refresh-token family associated with the caller's cookie."""
    now = datetime.now(tz=UTC)
    family_id: uuid.UUID | None = None
    actor = user if user is not None and getattr(user, "is_authenticated", False) else None

    if raw_token:
        token_hash = hash_token_sha256(raw_token)
        with transaction.atomic():
            token_obj = RefreshToken.objects.filter(token_hash=token_hash).first()
            if token_obj is not None:
                family_id = token_obj.family_id
                if actor is None:
                    actor = token_obj.user
                RefreshToken.objects.filter(
                    family_id=family_id,
                    revoked_at__isnull=True,
                ).update(revoked_at=now)

    record_audit_event(
        action="auth.logout",
        actor=actor,
        target_type="refresh_token_family" if family_id else "session",
        target_id=str(family_id) if family_id else "",
        metadata={"family_revoked": bool(family_id)},
        ip_hash=ip_hash,
    )


def enroll_mfa(user: User, *, ip_hash: str = "") -> tuple[str, str]:
    """Generate and encrypt a fresh TOTP secret without enabling MFA until verified."""
    enforce_rate_limit(f"mfa:user:{user.id}", limit=10, window_seconds=900)
    secret = pyotp.random_base32()
    email_label = user.get_email() or str(user.id)
    with transaction.atomic():
        user.set_totp_secret(secret)
        user.mfa_enabled = False
        user.save(update_fields=["totp_secret_enc", "mfa_enabled", "updated_at"])
        record_audit_event(
            action="auth.mfa.enrolled",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"status": "pending_verification"},
            ip_hash=ip_hash,
        )
    provisioning_uri = pyotp.TOTP(secret).provisioning_uri(
        name=email_label, issuer_name="Metsie-Maya"
    )
    return secret, provisioning_uri


def verify_mfa_enrollment(user: User, code: str, *, ip_hash: str = "") -> None:
    """Confirm a TOTP code to activate MFA on an authenticated staff/admin account."""
    enforce_rate_limit(f"mfa:user:{user.id}", limit=10, window_seconds=900)
    secret = user.get_totp_secret()
    if not secret:
        raise AuthenticationFailed("MFA enrollment has not been started.", code="mfa_not_enrolled")
    if not pyotp.TOTP(secret).verify(code.strip(), valid_window=1):
        record_audit_event(
            action="auth.mfa.failed",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"purpose": "enrollment"},
            ip_hash=ip_hash,
        )
        raise AuthenticationFailed("Invalid verification code.", code="mfa_invalid_code")

    with transaction.atomic():
        user.mfa_enabled = True
        user.save(update_fields=["mfa_enabled", "updated_at"])
        record_audit_event(
            action="auth.mfa.enabled",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"outcome": "enabled"},
            ip_hash=ip_hash,
        )


def verify_mfa_login(mfa_challenge_token: str, code: str, *, ip_hash: str = "") -> SessionResult:
    """Verify an MFA challenge JWT + TOTP code and issue full session tokens."""
    if ip_hash:
        enforce_rate_limit(f"mfa_login:ip:{ip_hash}", limit=15, window_seconds=900)

    claims = decode_jwt(mfa_challenge_token, expected_type="mfa_challenge")
    try:
        user_id = uuid.UUID(str(claims.get("sub", "")))
    except ValueError as exc:
        raise AuthenticationFailed("Invalid MFA challenge.", code="invalid_token") from exc

    enforce_rate_limit(f"mfa:user:{user_id}", limit=10, window_seconds=900)

    user = User.objects.filter(id=user_id, is_active=True, deleted_at__isnull=True).first()
    if user is None or not user.mfa_enabled:
        raise AuthenticationFailed("MFA challenge is not valid.", code="mfa_invalid")

    secret = user.get_totp_secret()
    if not secret or not pyotp.TOTP(secret).verify(code.strip(), valid_window=1):
        record_audit_event(
            action="auth.mfa.failed",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"purpose": "login"},
            ip_hash=ip_hash,
        )
        raise AuthenticationFailed("Invalid verification code.", code="mfa_invalid_code")

    with transaction.atomic():
        access_token = mint_access_token(user)
        _rt_obj, raw_refresh = _new_refresh_token(user)
        record_audit_event(
            action="auth.login.succeeded",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            metadata={"mfa_required": True, "outcome": "ok"},
            ip_hash=ip_hash,
        )

    return SessionResult(
        user=user,
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in_seconds=int(settings.JWT_ACCESS_TTL_SECONDS),
    )
