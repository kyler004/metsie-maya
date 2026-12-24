"""Shared PostgreSQL-backed rate limiting (Redis-swappable adapter seam)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from django.db import connection
from rest_framework.exceptions import Throttled

from apps.core.crypto import hash_ip
from apps.core.models import RateLimitBucket


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    count: int
    limit: int
    retry_after_seconds: int


class RateLimiter(Protocol):
    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult: ...

    def check_only(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult: ...


def _window_bounds(
    window_seconds: int, *, now: datetime | None = None
) -> tuple[datetime, datetime, int]:
    current = now or datetime.now(tz=UTC)
    epoch = int(current.timestamp())
    start_epoch = (epoch // window_seconds) * window_seconds
    end_epoch = start_epoch + window_seconds
    retry_after = max(1, end_epoch - epoch)
    return (
        datetime.fromtimestamp(start_epoch, tz=UTC),
        datetime.fromtimestamp(end_epoch, tz=UTC),
        retry_after,
    )


class PostgresRateLimiter:
    """Atomic fixed-window counter backed by `rate_limit_buckets`."""

    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> RateLimitResult:
        window_start, expires_at, retry_after = _window_bounds(window_seconds, now=now)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO rate_limit_buckets (bucket_key, window_start, count, expires_at)
                VALUES (%s, %s, 1, %s)
                ON CONFLICT (bucket_key, window_start)
                DO UPDATE SET count = rate_limit_buckets.count + 1
                RETURNING count;
                """,
                [key[:160], window_start, expires_at],
            )
            row = cursor.fetchone()
        count = int(row[0]) if row else 1
        return RateLimitResult(
            allowed=count <= limit,
            count=count,
            limit=limit,
            retry_after_seconds=retry_after,
        )

    def check_only(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> RateLimitResult:
        window_start, _expires_at, retry_after = _window_bounds(window_seconds, now=now)
        bucket = (
            RateLimitBucket.objects.filter(bucket_key=key[:160], window_start=window_start)
            .only("count")
            .first()
        )
        count = int(bucket.count) if bucket else 0
        return RateLimitResult(
            allowed=count < limit,
            count=count,
            limit=limit,
            retry_after_seconds=retry_after,
        )


_default_limiter = PostgresRateLimiter()


def enforce_rate_limit(
    key: str,
    *,
    limit: int,
    window_seconds: int,
    limiter: RateLimiter | None = None,
) -> RateLimitResult:
    """Increment the bucket and raise DRF Throttled (429) if the limit is exceeded."""
    result = (limiter or _default_limiter).check_and_increment(
        key,
        limit=limit,
        window_seconds=window_seconds,
    )
    if not result.allowed:
        raise Throttled(wait=result.retry_after_seconds)
    return result


def get_rate_limiter() -> PostgresRateLimiter:
    return _default_limiter


def get_client_ip_hash(request) -> str:
    """Extract client IP and return its HMAC-SHA256 digest (never returns raw IP)."""
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    raw_ip = (
        forwarded_for.split(",")[0].strip()
        if forwarded_for
        else request.META.get("REMOTE_ADDR", "")
    )
    return hash_ip(raw_ip)


__all__ = [
    "PostgresRateLimiter",
    "RateLimitResult",
    "RateLimiter",
    "enforce_rate_limit",
    "get_client_ip_hash",
    "get_rate_limiter",
]
