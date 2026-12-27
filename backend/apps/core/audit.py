"""Immutable audit-log writer with strict allowlist metadata scrubbing."""

from __future__ import annotations

from typing import Any

from apps.core.middleware import get_correlation_id
from apps.core.models import AuditLog

ALLOWED_METADATA_KEYS = frozenset(
    {
        "purpose",
        "locale",
        "channel",
        "reason",
        "outcome",
        "mfa_required",
        "family_revoked",
        "attempts",
        "role",
        "status",
        "wave_number",
        "radius_km",
        "units_needed",
        "urgency",
        "blood_group",
        "count",
        "city_slug",
        "facility_type",
        "previous_status",
        "is_active",
        "is_available",
        "has_work_pin",
        "consent_version",
        "source",
        "pledge_count",
        "extend_hours",
        "verified_blood_group",
        "match_mode",
        "matched_count",
        "dispatched_count",
        "alerts_cancelled",
    }
)

_FORBIDDEN_SUBSTRINGS = (
    "phone",
    "email",
    "otp",
    "code",
    "token",
    "secret",
    "password",
    "lat",
    "lon",
    "coord",
    "location",
    "address",
    "hiv",
    "hepatitis",
    "lab",
)

_MAX_STR_LEN = 120


def scrub_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Filter audit metadata strictly to allowlisted non-PII keys and bounded primitives."""
    if not metadata:
        return {}

    cleaned: dict[str, Any] = {}
    for key, value in metadata.items():
        key_str = str(key).strip()
        key_lower = key_str.lower()
        if key_str not in ALLOWED_METADATA_KEYS:
            continue
        if any(bad in key_lower for bad in _FORBIDDEN_SUBSTRINGS):
            continue
        if isinstance(value, bool | int | float) or value is None:
            cleaned[key_str] = value
        elif isinstance(value, str):
            cleaned[key_str] = value[:_MAX_STR_LEN]
    return cleaned


def record_audit_event(
    *,
    action: str,
    actor=None,
    actor_id=None,
    actor_role: str = "",
    hospital_id=None,
    target_type: str = "",
    target_id: str = "",
    metadata: dict[str, Any] | None = None,
    ip_hash: str = "",
) -> AuditLog:
    """Persist an append-only AuditLog record with scrubbed metadata and correlation ID."""
    resolved_actor_id = actor_id
    resolved_role = actor_role
    resolved_hospital_id = hospital_id

    if actor is not None and getattr(actor, "is_authenticated", False):
        if resolved_actor_id is None:
            resolved_actor_id = getattr(actor, "id", None)
        if not resolved_role:
            resolved_role = str(getattr(actor, "role", ""))
        if resolved_hospital_id is None:
            resolved_hospital_id = getattr(actor, "hospital_id", None)

    return AuditLog.objects.create(
        actor_id=resolved_actor_id,
        actor_role=resolved_role[:32],
        hospital_id=resolved_hospital_id,
        action=action[:64],
        target_type=target_type[:64],
        target_id=str(target_id)[:64],
        metadata_json=scrub_metadata(metadata),
        ip_hash=ip_hash[:64],
        correlation_id=get_correlation_id()[:64],
    )
