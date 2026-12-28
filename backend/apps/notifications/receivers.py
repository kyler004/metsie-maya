"""Signal receivers wiring matching alerts and donor erasure into notifications."""

from __future__ import annotations

from django.dispatch import receiver

from apps.donors.signals import donor_erasing
from apps.matching.signals import request_cancellations_ready, wave_alerts_created
from apps.notifications.models import PushSubscription
from apps.notifications.tasks import (
    enqueue_cancellation_notifications,
    enqueue_wave_notifications,
)


@receiver(wave_alerts_created)
def handle_wave_alerts_created(sender, *, request_id, wave_id, alert_ids, **kwargs) -> None:
    """Enqueue outbound Push/SMS delivery when a wave creates DonationAlert rows."""
    if alert_ids:
        enqueue_wave_notifications(
            request_id=request_id,
            wave_id=wave_id,
            alert_ids=list(alert_ids),
        )


@receiver(request_cancellations_ready)
def handle_request_cancellations_ready(sender, *, request_id, status, alert_ids, **kwargs) -> None:
    """Enqueue outbound Push/SMS cancellation notices when alerts are cancelled."""
    if alert_ids:
        enqueue_cancellation_notifications(
            request_id=request_id,
            closed_status=status,
            alert_ids=list(alert_ids),
        )


@receiver(donor_erasing)
def handle_donor_erasing(sender, *, user, now, **kwargs) -> None:
    """Hard-delete all encrypted Web Push subscriptions when a donor erases their account."""
    PushSubscription.objects.filter(user=user).delete()
