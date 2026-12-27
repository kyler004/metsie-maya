"""Procrastinate tasks and idempotent enqueue helpers for waves, cancellations, and reaping."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from django.db import transaction
from procrastinate.contrib.django import app
from procrastinate.exceptions import AlreadyEnqueued

logger = logging.getLogger(__name__)


@app.task(queue="matching")
def execute_alert_wave_task(
    request_id: str,
    wave_number: int,
    allow_rerun: bool = False,
) -> None:
    """Execute one geographic matching wave for a BloodRequest."""
    from apps.matching.services import execute_alert_wave

    execute_alert_wave(
        uuid.UUID(request_id),
        wave_number=int(wave_number),
        allow_rerun=bool(allow_rerun),
    )


@app.task(queue="notifications")
def dispatch_cancellation_alerts_task(request_id: str, closed_status: str) -> None:
    """Mark and emit cancellation alerts when a BloodRequest is closed, fulfilled, or expired."""
    from apps.matching.services import dispatch_cancellation_alerts

    dispatch_cancellation_alerts(uuid.UUID(request_id), closed_status=closed_status)


@app.periodic(cron="*/5 * * * *")
@app.task(queue="maintenance", queueing_lock="run_matching_maintenance")
def run_matching_maintenance_task(timestamp: int) -> None:
    """Periodic 5-minute reaper recovering stale waves and expiring overdue requests/pledges."""
    from apps.matching.services import run_matching_maintenance

    run_matching_maintenance()


def enqueue_wave_job(
    request_id: uuid.UUID,
    *,
    wave_number: int,
    allow_rerun: bool = False,
    schedule_at: datetime | None = None,
) -> int | None:
    """Idempotently enqueue an alert-wave task without poisoning enclosing transactions."""
    suffix = ":rerun" if allow_rerun else ""
    lock_key = f"wave:{request_id}:{int(wave_number)}{suffix}"
    options: dict[str, object] = {
        "lock": lock_key,
        "queueing_lock": lock_key,
    }
    if schedule_at is not None:
        options["schedule_at"] = schedule_at

    try:
        with transaction.atomic():
            return execute_alert_wave_task.configure(**options).defer(
                request_id=str(request_id),
                wave_number=int(wave_number),
                allow_rerun=bool(allow_rerun),
            )
    except AlreadyEnqueued:
        logger.info(
            "wave_job_coalesced",
            extra={"request_id": str(request_id), "wave_number": int(wave_number)},
        )
        return None


def enqueue_cancellation_job(
    request_id: uuid.UUID,
    *,
    closed_status: str,
) -> int | None:
    """Idempotently enqueue cancellation alert dispatch for a terminal BloodRequest."""
    lock_key = f"cancel:{request_id}"
    try:
        with transaction.atomic():
            return dispatch_cancellation_alerts_task.configure(
                lock=lock_key,
                queueing_lock=lock_key,
            ).defer(
                request_id=str(request_id),
                closed_status=str(closed_status),
            )
    except AlreadyEnqueued:
        logger.info(
            "cancellation_job_coalesced",
            extra={"request_id": str(request_id), "closed_status": closed_status},
        )
        return None
