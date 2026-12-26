"""PostGIS City and Hospital models for Metsié-Maya."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q


def default_wave_radii_km() -> list[int]:
    """Return default expanding wave radii (km) for pilot cities."""
    return [5, 15, 30]


class City(models.Model):
    """Pilot and rollout city configuration driving wave schedules and cooldown defaults."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=64, unique=True)
    name_fr = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120)
    timezone = models.CharField(max_length=64, default="Africa/Douala")
    center_point = gis_models.PointField(geography=True, srid=4326)
    wave_radii_km = ArrayField(
        models.PositiveSmallIntegerField(),
        default=default_wave_radii_km,
    )
    wave_interval_minutes = models.PositiveSmallIntegerField(default=12)
    default_pledge_multiplier = models.PositiveSmallIntegerField(default=2)
    cooldown_male_days = models.PositiveSmallIntegerField(default=90)
    cooldown_female_days = models.PositiveSmallIntegerField(default=120)
    cooldown_unspecified_days = models.PositiveSmallIntegerField(default=120)
    daily_alert_cap = models.PositiveSmallIntegerField(default=2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cities"
        verbose_name_plural = "cities"
        constraints = [
            models.CheckConstraint(
                condition=Q(wave_interval_minutes__gte=1),
                name="ck_cities_wave_interval_pos",
            ),
            models.CheckConstraint(
                condition=Q(default_pledge_multiplier__gte=1),
                name="ck_cities_pledge_mult_pos",
            ),
            models.CheckConstraint(
                condition=Q(daily_alert_cap__gte=1),
                name="ck_cities_daily_cap_pos",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "slug"], name="idx_cities_active_slug"),
        ]

    def __str__(self) -> str:
        return f"{self.slug} ({self.name_fr})"


class FacilityType(models.TextChoices):
    HOSPITAL = "HOSPITAL", "Hospital"
    BLOOD_BANK = "BLOOD_BANK", "Blood Bank"
    CLINIC = "CLINIC", "Clinic"


class HospitalStatus(models.TextChoices):
    PENDING = "PENDING", "Pending Verification"
    VERIFIED = "VERIFIED", "Verified"
    SUSPENDED = "SUSPENDED", "Suspended"


class Hospital(models.Model):
    """Medical facilities and blood banks scoped to a city with GiST spatial index."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        related_name="hospitals",
        db_index=False,
    )
    name = models.CharField(max_length=160)
    facility_type = models.CharField(
        max_length=24,
        choices=FacilityType.choices,
        default=FacilityType.HOSPITAL,
    )
    status = models.CharField(
        max_length=24,
        choices=HospitalStatus.choices,
        default=HospitalStatus.PENDING,
    )
    address_text = models.CharField(max_length=255)
    public_phone = models.CharField(max_length=32, blank=True, default="")
    license_reference = models.CharField(max_length=120, blank=True, default="")
    location = gis_models.PointField(geography=True, srid=4326, spatial_index=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_hospitals",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hospitals"
        constraints = [
            models.UniqueConstraint(
                fields=["city", "name"],
                name="uq_hospitals_city_name",
            ),
        ]
        indexes = [
            models.Index(
                fields=["city", "status", "name"],
                name="idx_hospitals_city_status_name",
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="idx_hospitals_status_created",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} [{self.status}]"
