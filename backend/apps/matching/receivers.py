"""Signal receivers wiring request lifecycle and donor privacy signals to matching."""

from __future__ import annotations

from typing import Any

from django.dispatch import receiver

from apps.donors.signals import donor_erasing, donor_export_collect
from apps.matching.compatibility import wave_plan_for_city
from apps.matching.models import DonationAlert
from apps.matching.tasks import enqueue_cancellation_job, enqueue_wave_job
from apps.requests.models import BloodRequest, RequestStatus
from apps.requests.signals import request_activated, request_closed


@receiver(request_activated)
def handle_request_activated(sender, *, request_id, reason, **kwargs) -> None:
    """Enqueue the immediate/next matching wave when a request activates or reopens."""
    req = (
        BloodRequest.objects.select_related("city")
        .filter(id=request_id)
        .only("id", "city", "status", "require_isogroup_only", "current_wave_number")
        .first()
    )
    if req is None or req.status != RequestStatus.ACTIVE:
        return

    plan = wave_plan_for_city(req.city, require_isogroup_only=req.require_isogroup_only)
    total_waves = len(plan)
    if req.current_wave_number <= 0:
        wave_number = 1
        allow_rerun = False
    elif req.current_wave_number < total_waves:
        wave_number = req.current_wave_number + 1
        allow_rerun = False
    else:
        wave_number = total_waves
        allow_rerun = True

    enqueue_wave_job(req.id, wave_number=wave_number, allow_rerun=allow_rerun)


@receiver(request_closed)
def handle_request_closed(sender, *, request_id, status, **kwargs) -> None:
    """Enqueue cancellation alert dispatch when a request reaches a terminal broadcast state."""
    if status in (RequestStatus.FULFILLED, RequestStatus.CLOSED, RequestStatus.EXPIRED):
        enqueue_cancellation_job(request_id, closed_status=status)


@receiver(donor_erasing)
def handle_donor_erasing(sender, *, user, now, **kwargs) -> None:
    """Delete all alert rows owned by an erased donor account."""
    DonationAlert.objects.filter(donor=user).delete()


@receiver(donor_export_collect)
def handle_donor_export_collect(sender, *, user, **kwargs) -> dict[str, list[dict[str, Any]]]:
    """Collect a donor's own alert inbox history for JSON data portability export."""
    alerts: list[dict[str, Any]] = []
    for alert in (
        DonationAlert.objects.filter(donor=user)
        .select_related("request", "request__hospital", "wave")
        .order_by("-sent_at", "-id")
        .iterator(chunk_size=500)
    ):
        alerts.append(
            {
                "id": str(alert.id),
                "request_id": str(alert.request_id),
                "wave_number": alert.wave.wave_number,
                "hospital_name": alert.request.hospital.name,
                "blood_group_needed": alert.request.blood_group_needed,
                "urgency": alert.request.urgency,
                "distance_band": alert.distance_band,
                "primary_channel": alert.primary_channel,
                "response_status": alert.response_status,
                "sent_at": alert.sent_at.isoformat(),
                "responded_at": alert.responded_at.isoformat() if alert.responded_at else None,
                "cancellation_sent_at": (
                    alert.cancellation_sent_at.isoformat() if alert.cancellation_sent_at else None
                ),
            }
        )
    return {"alerts": alerts}
