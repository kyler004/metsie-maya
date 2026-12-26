"""Domain services for city config and hospital verification/suspension workflows."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from django.contrib.gis.geos import Point
from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.cities.models import City, Hospital, HospitalStatus
from apps.core.audit import record_audit_event


class HospitalStateError(APIException):
    """Raised on invalid hospital verification/suspension state transitions."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "hospital_invalid_state"
    default_detail = "Hospital cannot transition to the requested state."


def _point_from_lat_lng(lat: float, lng: float) -> Point:
    return Point(float(lng), float(lat), srid=4326)


def create_city(data: dict[str, Any], *, actor, ip_hash: str = "") -> City:
    """Create a new pilot/rollout city and record an immutable audit event."""
    lat = data.pop("center_lat")
    lng = data.pop("center_lng")
    with transaction.atomic():
        city = City.objects.create(center_point=_point_from_lat_lng(lat, lng), **data)
        record_audit_event(
            action="admin.city.created",
            actor=actor,
            target_type="city",
            target_id=str(city.id),
            metadata={"city_slug": city.slug, "is_active": city.is_active},
            ip_hash=ip_hash,
        )
    return city


def update_city(city: City, data: dict[str, Any], *, actor, ip_hash: str = "") -> City:
    """Update city parameters and record an immutable audit event."""
    lat = data.pop("center_lat", None)
    lng = data.pop("center_lng", None)
    update_fields: list[str] = []

    if lat is not None or lng is not None:
        new_lat = lat if lat is not None else city.center_point.y
        new_lng = lng if lng is not None else city.center_point.x
        city.center_point = _point_from_lat_lng(new_lat, new_lng)
        update_fields.append("center_point")

    for field, value in data.items():
        setattr(city, field, value)
        update_fields.append(field)

    if update_fields:
        update_fields.append("updated_at")
        with transaction.atomic():
            city.save(update_fields=update_fields)
            record_audit_event(
                action="admin.city.updated",
                actor=actor,
                target_type="city",
                target_id=str(city.id),
                metadata={"city_slug": city.slug, "is_active": city.is_active},
                ip_hash=ip_hash,
            )
    return city


def create_hospital(data: dict[str, Any], *, actor, ip_hash: str = "") -> Hospital:
    """Register a hospital in PENDING status and record an immutable audit event."""
    lat = data.pop("lat")
    lng = data.pop("lng")
    city = data.pop("city")
    with transaction.atomic():
        hospital = Hospital.objects.create(
            city=city,
            location=_point_from_lat_lng(lat, lng),
            status=HospitalStatus.PENDING,
            **data,
        )
        record_audit_event(
            action="admin.hospital.created",
            actor=actor,
            hospital_id=hospital.id,
            target_type="hospital",
            target_id=str(hospital.id),
            metadata={
                "city_slug": city.slug,
                "facility_type": hospital.facility_type,
                "status": HospitalStatus.PENDING,
            },
            ip_hash=ip_hash,
        )
    return hospital


def verify_hospital(hospital_id: uuid.UUID, *, actor, ip_hash: str = "") -> Hospital:
    """Verify a PENDING or SUSPENDED hospital under row lock and audit the transition."""
    error: HospitalStateError | None = None
    hospital: Hospital | None = None

    with transaction.atomic():
        hospital = Hospital.objects.select_for_update().select_related("city").get(id=hospital_id)
        if hospital.status == HospitalStatus.VERIFIED:
            error = HospitalStateError(
                "Hospital is already verified.",
                code="hospital_already_verified",
            )
        else:
            prev_status = hospital.status
            hospital.status = HospitalStatus.VERIFIED
            hospital.verified_by = actor
            hospital.verified_at = datetime.now(tz=UTC)
            hospital.suspension_reason = ""
            hospital.save(
                update_fields=[
                    "status",
                    "verified_by",
                    "verified_at",
                    "suspension_reason",
                    "updated_at",
                ]
            )
            record_audit_event(
                action="admin.hospital.verified",
                actor=actor,
                hospital_id=hospital.id,
                target_type="hospital",
                target_id=str(hospital.id),
                metadata={
                    "previous_status": prev_status,
                    "status": HospitalStatus.VERIFIED,
                    "city_slug": hospital.city.slug,
                    "facility_type": hospital.facility_type,
                },
                ip_hash=ip_hash,
            )

    if error is not None:
        raise error
    assert hospital is not None
    return hospital


def suspend_hospital(
    hospital_id: uuid.UUID,
    *,
    reason: str = "",
    actor,
    ip_hash: str = "",
) -> Hospital:
    """Suspend a PENDING or VERIFIED hospital under row lock and audit the transition."""
    error: HospitalStateError | None = None
    hospital: Hospital | None = None

    with transaction.atomic():
        hospital = Hospital.objects.select_for_update().select_related("city").get(id=hospital_id)
        if hospital.status == HospitalStatus.SUSPENDED:
            error = HospitalStateError(
                "Hospital is already suspended.",
                code="hospital_already_suspended",
            )
        else:
            prev_status = hospital.status
            hospital.status = HospitalStatus.SUSPENDED
            hospital.suspension_reason = reason.strip()[:240]
            hospital.save(update_fields=["status", "suspension_reason", "updated_at"])
            record_audit_event(
                action="admin.hospital.suspended",
                actor=actor,
                hospital_id=hospital.id,
                target_type="hospital",
                target_id=str(hospital.id),
                metadata={
                    "previous_status": prev_status,
                    "status": HospitalStatus.SUSPENDED,
                    "city_slug": hospital.city.slug,
                    "facility_type": hospital.facility_type,
                    "reason": hospital.suspension_reason,
                },
                ip_hash=ip_hash,
            )

    if error is not None:
        raise error
    assert hospital is not None
    return hospital
