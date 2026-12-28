"""Procrastinate tasks and chunked enqueue helpers for Push/SMS delivery."""

from __future__ import annotations

import logging
import uuid

from django.db import transaction
from procrastinate.contrib.django import app
from procrastinate.exceptions import AlreadyEnqueued

from apps.core.db import BULK_CHUNK_SIZE, iter_chunks

logger = logging.getLogger(__name__)


@app.task(queue="notifications")
def deliver_wave_notifications_task(
    request_id: str,
    wave_id: str,
    alert_ids: list[str],
) -> None:
    """Deliver Push/SMS alerts for one batch of newly created wave DonationAlerts."""
    from apps.notifications.services import dispatch_wave_notifications

    dispatch_wave_notifications([uuid.UUID(aid) for aid in alert_ids])


@app.task(queue="notifications")
def deliver_cancellation_notifications_task(
    request_id: str,
    closed_status: str,
    alert_ids: list[str],
) -> None:
    """Deliver Push/SMS cancellation notices for a closed/fulfilled/expired request."""
    from apps.notifications.services import dispatch_cancellation_notifications

    dispatch_cancellation_notifications(
        [uuid.UUID(aid) for aid in alert_ids],
        closed_status=closed_status,
    )


def enqueue_wave_notifications(
    *,
    request_id: uuid.UUID,
    wave_id: uuid.UUID,
    alert_ids: list[uuid.UUID],
) -> list[int]:
    """Enqueue chunked wave delivery tasks safely with coalescing locks."""
    job_ids: list[int] = []
    for chunk_idx, chunk in enumerate(iter_chunks(alert_ids, size=BULK_CHUNK_SIZE)):
        lock_key = f"notify_wave:{wave_id}:{chunk_idx}"
        try:
            with transaction.atomic():
                job_id = deliver_wave_notifications_task.configure(
                    lock=lock_key,
                    queueing_lock=lock_key,
                ).defer(
                    request_id=str(request_id),
                    wave_id=str(wave_id),
                    alert_ids=[str(aid) for aid in chunk],
                )
                job_ids.append(job_id)
        except AlreadyEnqueued:
            logger.info(
                "wave_notification_job_coalesced",
                extra={"wave_id": str(wave_id), "chunk_idx": chunk_idx},
            )
    return job_ids


def enqueue_cancellation_notifications(
    *,
    request_id: uuid.UUID,
    closed_status: str,
    alert_ids: list[uuid.UUID],
) -> list[int]:
    """Enqueue chunked cancellation delivery tasks safely with coalescing locks."""
    job_ids: list[int] = []
    for chunk_idx, chunk in enumerate(iter_chunks(alert_ids, size=BULK_CHUNK_SIZE)):
        lock_key = f"notify_cancel:{request_id}:{chunk_idx}"
        try:
            with transaction.atomic():
                job_id = deliver_cancellation_notifications_task.configure(
                    lock=lock_key,
                    queueing_lock=lock_key,
                ).defer(
                    request_id=str(request_id),
                    closed_status=str(closed_status),
                    alert_ids=[str(aid) for aid in chunk],
                )
                job_ids.append(job_id)
        except AlreadyEnqueued:
            logger.info(
                "cancellation_notification_job_coalesced",
                extra={"request_id": str(request_id), "chunk_idx": chunk_idx},
            )
    return job_ids
