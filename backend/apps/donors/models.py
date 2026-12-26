"""Minimal, non-diagnostic PostGIS DonorProfile model for Metsié-Maya."""

from __future__ import annotations

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.contrib.postgres.indexes import GistIndex
from django.db import models
from django.db.models import Q


class BloodGroup(models.TextChoices):
    A_POS = "A+", "A+"
    A_NEG = "A-", "A-"
    B_POS = "B+", "B+"
    B_NEG = "B-", "B-"
    AB_POS = "AB+", "AB+"
    AB_NEG = "AB-", "AB-"
    O_POS = "O+", "O+"
    O_NEG = "O-", "O-"
    UNKNOWN = "UNKNOWN", "Unknown"


class BloodGroupStatus(models.TextChoices):
    SELF_DECLARED = "SELF_DECLARED", "Self-declared"
    HOSPITAL_VERIFIED = "HOSPITAL_VERIFIED", "Hospital-verified"


class SexForCooldown(models.TextChoices):
    MALE = "MALE", "Male"
    FEMALE = "FEMALE", "Female"
    UNSPECIFIED = "UNSPECIFIED", "Unspecified"


class DonorProfile(models.Model):
    """Minimal non-diagnostic donor profile.

    Explicitly excludes lab results, disease flags, diagnoses, deferral reason text,
    and government ID numbers (see docs/ARCHITECTURE.md §6.1).
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        primary_key=True,
        on_delete=models.CASCADE,
        related_name="donor_profile",
    )
    city = models.ForeignKey(
        "cities.City",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="donor_profiles",
        db_index=False,
    )
    blood_group = models.CharField(
        max_length=12,
        choices=BloodGroup.choices,
        default=BloodGroup.UNKNOWN,
    )
    blood_group_status = models.CharField(
        max_length=24,
        choices=BloodGroupStatus.choices,
        default=BloodGroupStatus.SELF_DECLARED,
    )
    sex_for_cooldown = models.CharField(
        max_length=16,
        choices=SexForCooldown.choices,
        default=SexForCooldown.UNSPECIFIED,
    )
    custom_cooldown_days = models.PositiveSmallIntegerField(null=True, blank=True)
    last_donation_at = models.DateField(null=True, blank=True)
    next_eligible_at = models.DateField(null=True, blank=True)
    eligible_after = models.DateField(null=True, blank=True)
    is_available = models.BooleanField(default=False)
    location_home = gis_models.PointField(
        geography=True,
        srid=4326,
        null=True,
        blank=True,
        spatial_index=False,
    )
    location_work = gis_models.PointField(
        geography=True,
        srid=4326,
        null=True,
        blank=True,
        spatial_index=False,
    )
    location_updated_at = models.DateTimeField(null=True, blank=True)
    daily_alert_count = models.PositiveSmallIntegerField(default=0)
    daily_alert_window_date = models.DateField(null=True, blank=True)
    last_alerted_at = models.DateTimeField(null=True, blank=True)
    push_opt_in = models.BooleanField(default=False)
    sms_opt_in = models.BooleanField(default=True)
    consent_version = models.CharField(max_length=32, blank=True, default="")
    consented_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "donor_profiles"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(custom_cooldown_days__isnull=True)
                    | (Q(custom_cooldown_days__gte=1) & Q(custom_cooldown_days__lte=365))
                ),
                name="ck_donor_custom_cooldown_range",
            ),
        ]
        indexes = [
            GistIndex(
                fields=["location_home"],
                condition=(
                    Q(is_available=True)
                    & ~Q(blood_group=BloodGroup.UNKNOWN)
                    & Q(location_home__isnull=False)
                ),
                name="idx_donor_home_gist",
            ),
            GistIndex(
                fields=["location_work"],
                condition=(
                    Q(is_available=True)
                    & ~Q(blood_group=BloodGroup.UNKNOWN)
                    & Q(location_work__isnull=False)
                ),
                name="idx_donor_work_gist",
            ),
            models.Index(
                fields=["city", "blood_group", "next_eligible_at"],
                condition=Q(is_available=True) & ~Q(blood_group=BloodGroup.UNKNOWN),
                name="idx_donor_match_btree",
            ),
        ]

    def __str__(self) -> str:
        return f"DonorProfile({self.user_id}, {self.blood_group})"
