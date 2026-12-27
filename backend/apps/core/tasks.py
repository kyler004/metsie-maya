"""Periodic TTL cleanup tasks for expired OTPs, refresh tokens, and rate-limit buckets."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from django.db.models import Model, Q
from procrastinate.contrib.django import app

from apps.core.db import BULK_CHUNK_SIZE
from apps.core.models import IdempotencyRecord, RateLimitBucket

logger = logging.getLogger(__name__)


def _delete_in_batches(
    model: type[Model],
    query: Q,
    *,
    batch_size: int = BULK_CHUNK_SIZE,
) -> int:
    """Delete matching rows in bounded primary-key chunks to avoid long table locks."""
    total_deleted = 0
    while True:
        pks = list(model.objects.filter(query).values_list("pk", flat=True)[:batch_size])
        if not pks:
            break
        deleted, _ = model.objects.filter(pk__in=pks).delete()
        total_deleted += deleted
    return total_deleted


def purge_expired_security_records(
    *,
    now: datetime | None = None,
    batch_size: int = BULK_CHUNK_SIZE,
) -> dict[str, int]:
    """Delete security artifacts past the retention windows defined in docs/ARCHITECTURE.md."""
    from apps.accounts.models import OtpChallenge, RefreshToken

    current = now or datetime.now(tz=UTC)
    otp_cutoff = current - timedelta(hours=24)
    token_cutoff = current - timedelta(days=30)
    bucket_cutoff = current - timedelta(hours=24)
    idempotency_cutoff = current - timedelta(hours=24)

    counts = {
        "otp_challenges": _delete_in_batches(
            OtpChallenge,
            Q(expires_at__lt=otp_cutoff),
            batch_size=batch_size,
        ),
        "refresh_tokens": _delete_in_batches(
            RefreshToken,
            Q(expires_at__lt=token_cutoff) | Q(revoked_at__lt=token_cutoff),
            batch_size=batch_size,
        ),
        "rate_limit_buckets": _delete_in_batches(
            RateLimitBucket,
            Q(expires_at__lt=bucket_cutoff),
            batch_size=batch_size,
        ),
        "idempotency_records": _delete_in_batches(
            IdempotencyRecord,
            Q(expires_at__lt=idempotency_cutoff),
            batch_size=batch_size,
        ),
    }
    logger.info("security_ttl_purge_completed", extra={"counts": counts})
    return counts


@app.periodic(cron="15 * * * *")
@app.task(queue="maintenance", queueing_lock="purge_expired_security_records")
def purge_expired_security_records_task(timestamp: int) -> None:
    """Procrastinate hourly maintenance job pruning expired auth/rate-limit records."""
    purge_expired_security_records()
