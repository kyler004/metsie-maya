"""BloodRequest, DonorPledge, and Donation models for Metsié-Maya."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class RequestSource(models.TextChoices):
    HOSPITAL = "HOSPITAL", "Hospital"
    FAMILY = "FAMILY", "Family"


class RequestStatus(models.TextChoices):
    PENDING_HOSPITAL_APPROVAL = "PENDING_HOSPITAL_APPROVAL", "Pending Hospital Approval"
    ACTIVE = "ACTIVE", "Active"
    PAUSED_TARGET_MET = "PAUSED_TARGET_MET", "Paused (Target Met)"
    FULFILLED = "FULFILLED", "Fulfilled"
    CLOSED = "CLOSED", "Closed"
    EXPIRED = "EXPIRED", "Expired"
    REJECTED = "REJECTED", "Rejected"


class RequestUrgency(models.TextChoices):
    CRITICAL = "CRITICAL", "Critical"
    URGENT = "URGENT", "Urgent"
    PLANNED = "PLANNED", "Planned"


class RequiredBloodGroup(models.TextChoices):
    A_POS = "A+", "A+"
    A_NEG = "A-", "A-"
    B_POS = "B+", "B+"
    B_NEG = "B-", "B-"
    AB_POS = "AB+", "AB+"
    AB_NEG = "AB-", "AB-"
    O_POS = "O+", "O+"
    O_NEG = "O-", "O-"


class PledgeStatus(models.TextChoices):
    PLEDGED = "PLEDGED", "Pledged"
    CHECKED_IN = "CHECKED_IN", "Checked In"
    DONATED = "DONATED", "Donated"
    CANCELLED = "CANCELLED", "Cancelled"
    EXPIRED = "EXPIRED", "Expired"
    DEFERRED_AT_SITE = "DEFERRED_AT_SITE", "Deferred at Site"


ACTIVE_PLEDGE_STATUSES = (
    PledgeStatus.PLEDGED,
    PledgeStatus.CHECKED_IN,
)

OPEN_REQUEST_STATUSES = (
    RequestStatus.ACTIVE,
    RequestStatus.PAUSED_TARGET_MET,
    RequestStatus.PENDING_HOSPITAL_APPROVAL,
)

TERMINAL_REQUEST_STATUSES = (
    RequestStatus.FULFILLED,
    RequestStatus.CLOSED,
    RequestStatus.EXPIRED,
    RequestStatus.REJECTED,
)


class BloodRequest(models.Model):
    """Urgent hospital or family-originated blood request with denormalized counters."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city = models.ForeignKey(
        "cities.City",
        on_delete=models.PROTECT,
        related_name="blood_requests",
    )
    hospital = models.ForeignKey(
        "cities.Hospital",
        on_delete=models.PROTECT,
        related_name="blood_requests",
        db_index=False,
    )
    source = models.CharField(max_length=16, choices=RequestSource.choices)
    status = models.CharField(max_length=32, choices=RequestStatus.choices)
    urgency = models.CharField(
        max_length=16,
        choices=RequestUrgency.choices,
        default=RequestUrgency.URGENT,
    )
    blood_group_needed = models.CharField(max_length=8, choices=RequiredBloodGroup.choices)
    units_needed = models.PositiveSmallIntegerField()
    target_pledge_count = models.PositiveSmallIntegerField()
    require_isogroup_only = models.BooleanField(default=False)
    ward_bed_ref = models.CharField(max_length=64, blank=True, default="")
    notes_public = models.CharField(max_length=280, blank=True, default="")

    # Encrypted family contact & hashed opaque tracking URL token (never exposed publicly).
    family_phone_enc = models.TextField(null=True, blank=True)
    family_phone_bidx = models.CharField(max_length=64, null=True, blank=True)
    tracking_token_hash = models.CharField(max_length=64, null=True, blank=True)

    created_by_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_blood_requests",
    )
    approved_by_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_blood_requests",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=240, blank=True, default="")

    # Expanding-wave state (driven by apps.matching in slice 5).
    current_wave_number = models.PositiveSmallIntegerField(default=0)
    current_radius_km = models.PositiveSmallIntegerField(default=0)
    next_wave_at = models.DateTimeField(null=True, blank=True)

    expires_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)

    # Transactional denormalized counters so 10s-polled dashboards avoid live COUNT(*).
    active_pledge_count = models.PositiveIntegerField(default=0)
    completed_donation_count = models.PositiveIntegerField(default=0)
    alerts_sent_count = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "blood_requests"
        constraints = [
            models.CheckConstraint(
                condition=Q(units_needed__gte=1),
                name="ck_requests_units_needed_pos",
            ),
            models.CheckConstraint(
                condition=Q(target_pledge_count__gte=1),
                name="ck_requests_target_pledge_pos",
            ),
            models.UniqueConstraint(
                fields=["tracking_token_hash"],
                condition=Q(tracking_token_hash__isnull=False),
                name="uq_req_tracking_token_hash",
            ),
        ]
        indexes = [
            models.Index(
                fields=["hospital", "status", "-created_at"],
                name="idx_req_hosp_status_created",
            ),
            models.Index(
                fields=["next_wave_at"],
                condition=Q(status=RequestStatus.ACTIVE),
                name="idx_requests_active_next_wave",
            ),
            models.Index(
                fields=["expires_at"],
                condition=Q(status__in=OPEN_REQUEST_STATUSES),
                name="idx_requests_open_expires_at",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.blood_group_needed} x{self.units_needed} [{self.status}]"


class DonorPledge(models.Model):
    """Donor commitment and one-time check-in PIN hash for a BloodRequest."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(
        BloodRequest,
        on_delete=models.CASCADE,
        related_name="pledges",
        db_index=False,
    )
    donor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donor_pledges",
        db_index=False,
    )
    donor_alias = models.CharField(max_length=120, blank=True, default="")
    blood_group_snapshot = models.CharField(max_length=12, blank=True, default="")
    blood_group_status_snapshot = models.CharField(max_length=24, blank=True, default="")
    distance_band = models.CharField(max_length=24, blank=True, default="")
    status = models.CharField(
        max_length=24,
        choices=PledgeStatus.choices,
        default=PledgeStatus.PLEDGED,
    )
    checkin_code_hash = models.CharField(max_length=64, blank=True, default="")
    checkin_expires_at = models.DateTimeField(null=True, blank=True)
    self_check_confirmed_at = models.DateTimeField()
    checked_in_by_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checked_in_pledges",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "donor_pledges"
        constraints = [
            models.UniqueConstraint(
                fields=["request", "donor"],
                condition=Q(
                    donor__isnull=False,
                    status__in=[
                        PledgeStatus.PLEDGED,
                        PledgeStatus.CHECKED_IN,
                        PledgeStatus.DONATED,
                    ],
                ),
                name="uq_pledge_active_request_donor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["request", "checkin_code_hash"],
                name="idx_pledge_req_checkin_hash",
            ),
            models.Index(
                fields=["donor", "-created_at"],
                name="idx_pledge_donor_created",
            ),
        ]

    def __str__(self) -> str:
        return f"Pledge({self.request_id}, {self.status})"


class Donation(models.Model):
    """Immutable record of a completed donation (donor FK SET NULL on account erasure)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    donor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donations",
        db_index=False,
    )
    hospital = models.ForeignKey(
        "cities.Hospital",
        on_delete=models.PROTECT,
        related_name="donations",
        db_index=False,
    )
    request = models.ForeignKey(
        BloodRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donations",
    )
    pledge = models.OneToOneField(
        DonorPledge,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donation",
    )
    blood_group_at_donation = models.CharField(
        max_length=8,
        choices=RequiredBloodGroup.choices,
    )
    donated_at = models.DateField()
    verified_by_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_donations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "donations"
        indexes = [
            models.Index(
                fields=["donor", "-donated_at"],
                name="idx_donations_donor_date",
            ),
            models.Index(
                fields=["hospital", "-donated_at"],
                name="idx_donations_hospital_date",
            ),
        ]

    def __str__(self) -> str:
        return f"Donation({self.blood_group_at_donation}, {self.donated_at.isoformat()})"
