"""AlertWave and DonationAlert models for the expanding-wave matching engine."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class MatchMode(models.TextChoices):
    ISOGROUP = "ISOGROUP", "Isogroup"
    COMPATIBLE = "COMPATIBLE", "Compatible"


class WaveStatus(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    RUNNING = "RUNNING", "Running"
    COMPLETED = "COMPLETED", "Completed"
    SKIPPED = "SKIPPED", "Skipped"
    FAILED = "FAILED", "Failed"


class AlertChannel(models.TextChoices):
    IN_APP = "IN_APP", "In-App"
    PUSH = "PUSH", "Web Push"
    SMS = "SMS", "SMS"


class DeliveryStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    SENT = "SENT", "Sent"
    DELIVERED = "DELIVERED", "Delivered"
    FAILED = "FAILED", "Failed"
    SKIPPED = "SKIPPED", "Skipped"


class AlertResponse(models.TextChoices):
    PENDING = "PENDING", "Pending"
    ACCEPTED = "ACCEPTED", "Accepted"
    DECLINED = "DECLINED", "Declined"
    CANCELLED = "CANCELLED", "Cancelled"


class AlertWave(models.Model):
    """Execution record for a single expanding geographic wave on a BloodRequest."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(
        "requests.BloodRequest",
        on_delete=models.CASCADE,
        related_name="alert_waves",
        db_index=False,
    )
    wave_number = models.PositiveSmallIntegerField()
    radius_km = models.PositiveSmallIntegerField()
    match_mode = models.CharField(
        max_length=16,
        choices=MatchMode.choices,
        default=MatchMode.ISOGROUP,
    )
    status = models.CharField(
        max_length=16,
        choices=WaveStatus.choices,
        default=WaveStatus.QUEUED,
    )
    matched_count = models.PositiveIntegerField(default=0)
    dispatched_count = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_summary = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "alert_waves"
        constraints = [
            models.UniqueConstraint(
                fields=["request", "wave_number"],
                name="uq_alert_waves_req_num",
            ),
            models.CheckConstraint(
                condition=Q(wave_number__gte=1),
                name="ck_alert_waves_num_pos",
            ),
            models.CheckConstraint(
                condition=Q(radius_km__gte=1),
                name="ck_alert_waves_radius_pos",
            ),
        ]
        indexes = [
            models.Index(
                fields=["started_at"],
                condition=Q(status=WaveStatus.RUNNING),
                name="idx_waves_running_started",
            ),
        ]

    def __str__(self) -> str:
        return f"Wave {self.wave_number} ({self.radius_km}km, {self.match_mode}) [{self.status}]"


class DonationAlert(models.Model):
    """Per-donor, per-request alert record preventing duplicate alerts across waves."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(
        "requests.BloodRequest",
        on_delete=models.CASCADE,
        related_name="donation_alerts",
        db_index=False,
    )
    wave = models.ForeignKey(
        AlertWave,
        on_delete=models.CASCADE,
        related_name="alerts",
    )
    donor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="donation_alerts",
        db_index=False,
    )
    distance_band = models.CharField(max_length=24, blank=True, default="")
    primary_channel = models.CharField(
        max_length=16,
        choices=AlertChannel.choices,
        default=AlertChannel.IN_APP,
    )
    push_status = models.CharField(
        max_length=16,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.PENDING,
    )
    sms_status = models.CharField(
        max_length=16,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.PENDING,
    )
    response_status = models.CharField(
        max_length=16,
        choices=AlertResponse.choices,
        default=AlertResponse.PENDING,
    )
    sent_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    cancellation_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "donation_alerts"
        constraints = [
            models.UniqueConstraint(
                fields=["request", "donor"],
                name="uq_alerts_request_donor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["donor", "-sent_at"],
                name="idx_alerts_donor_sent",
            ),
            models.Index(
                fields=["request", "cancellation_sent_at"],
                condition=Q(cancellation_sent_at__isnull=True),
                name="idx_alerts_req_cancel_pend",
            ),
        ]

    def __str__(self) -> str:
        return f"Alert({self.request_id}, {self.donor_id}, {self.response_status})"
