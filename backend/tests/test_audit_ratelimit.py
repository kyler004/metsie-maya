"""Integration tests for AuditLog immutability trigger, scrubber, rate limits, and TTL purge."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from django.db import DatabaseError, connection
from rest_framework.exceptions import Throttled

from apps.accounts.models import OtpChallenge, OtpPurpose, RefreshToken, User
from apps.core.audit import record_audit_event, scrub_metadata
from apps.core.models import IdempotencyRecord, RateLimitBucket
from apps.core.ratelimit import PostgresRateLimiter, enforce_rate_limit
from apps.core.tasks import purge_expired_security_records

pytestmark = pytest.mark.django_db


def test_metadata_scrubber_allowlist_and_forbidden_keys() -> None:
    raw = {
        "purpose": "DONOR_LOGIN",
        "locale": "fr",
        "attempts": 2,
        "phone": "+237670112233",
        "email": "a@b.cm",
        "otp_code": "123456",
        "tracking_token": "secret-tok",
        "latitude": 3.86,
        "hiv_status": "negative",
        "unknown_extra": "drop-me",
        "reason": "x" * 200,
    }
    cleaned = scrub_metadata(raw)
    assert cleaned == {
        "purpose": "DONOR_LOGIN",
        "locale": "fr",
        "attempts": 2,
        "reason": "x" * 120,
    }


def test_audit_log_blocks_orm_and_raw_sql_mutations() -> None:
    entry = record_audit_event(
        action="test.immutable",
        target_type="system",
        target_id="1",
        metadata={"outcome": "ok", "phone": "+237670000000"},
    )
    assert entry.metadata_json == {"outcome": "ok"}

    entry.action = "tampered"
    with pytest.raises(PermissionError):
        entry.save()

    with pytest.raises(PermissionError):
        entry.delete()

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute("UPDATE audit_logs SET action = 'hacked' WHERE id = %s;", [entry.id])

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_logs WHERE id = %s;", [entry.id])


def test_postgres_rate_limiter_atomic_increment_and_429() -> None:
    limiter = PostgresRateLimiter()
    key = "test:bucket:1"
    fixed_now = datetime(2026, 12, 24, 12, 0, 10, tzinfo=UTC)

    r1 = limiter.check_and_increment(key, limit=2, window_seconds=60, now=fixed_now)
    r2 = limiter.check_and_increment(key, limit=2, window_seconds=60, now=fixed_now)
    r3 = limiter.check_and_increment(key, limit=2, window_seconds=60, now=fixed_now)

    assert r1.allowed is True and r1.count == 1
    assert r2.allowed is True and r2.count == 2
    assert r3.allowed is False and r3.count == 3 and r3.retry_after_seconds > 0

    with pytest.raises(Throttled):
        enforce_rate_limit(key + ":api", limit=1, window_seconds=60, limiter=limiter)
        enforce_rate_limit(key + ":api", limit=1, window_seconds=60, limiter=limiter)


def test_purge_expired_security_records_respects_ttls() -> None:
    now = datetime.now(tz=UTC)
    donor = User.objects.create_donor(phone="+237677112233")

    old_otp = OtpChallenge.objects.create(
        phone_bidx="a" * 64,
        purpose=OtpPurpose.DONOR_LOGIN,
        code_hash="b" * 64,
        expires_at=now - timedelta(hours=30),
    )
    fresh_otp = OtpChallenge.objects.create(
        phone_bidx="c" * 64,
        purpose=OtpPurpose.DONOR_LOGIN,
        code_hash="d" * 64,
        expires_at=now - timedelta(hours=2),
    )

    old_rt = RefreshToken.objects.create(
        user=donor,
        token_hash="1" * 64,
        expires_at=now - timedelta(days=35),
    )
    fresh_rt = RefreshToken.objects.create(
        user=donor,
        token_hash="2" * 64,
        expires_at=now + timedelta(days=7),
    )

    old_bucket = RateLimitBucket.objects.create(
        bucket_key="old",
        window_start=now - timedelta(hours=40),
        count=1,
        expires_at=now - timedelta(hours=30),
    )
    fresh_bucket = RateLimitBucket.objects.create(
        bucket_key="fresh",
        window_start=now - timedelta(hours=1),
        count=1,
        expires_at=now,
    )

    old_idem = IdempotencyRecord.objects.create(
        scope="family_ticket:test",
        key_hash="e" * 64,
        request_hash="f" * 64,
        response_status=201,
        response_body_enc="v1:placeholder",
        expires_at=now - timedelta(hours=30),
    )
    fresh_idem = IdempotencyRecord.objects.create(
        scope="family_ticket:test",
        key_hash="9" * 64,
        request_hash="8" * 64,
        response_status=201,
        response_body_enc="v1:placeholder",
        expires_at=now + timedelta(hours=12),
    )

    counts = purge_expired_security_records(now=now, batch_size=10)
    assert counts == {
        "otp_challenges": 1,
        "refresh_tokens": 1,
        "rate_limit_buckets": 1,
        "idempotency_records": 1,
    }

    assert not OtpChallenge.objects.filter(id=old_otp.id).exists()
    assert OtpChallenge.objects.filter(id=fresh_otp.id).exists()
    assert not RefreshToken.objects.filter(id=old_rt.id).exists()
    assert RefreshToken.objects.filter(id=fresh_rt.id).exists()
    assert not RateLimitBucket.objects.filter(id=old_bucket.id).exists()
    assert RateLimitBucket.objects.filter(id=fresh_bucket.id).exists()
    assert not IdempotencyRecord.objects.filter(id=old_idem.id).exists()
    assert IdempotencyRecord.objects.filter(id=fresh_idem.id).exists()
