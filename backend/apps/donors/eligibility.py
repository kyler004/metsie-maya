"""Non-diagnostic donation cooldown and urgent-alert eligibility calculation."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

DEFAULT_COOLDOWN_MALE_DAYS = 90
DEFAULT_COOLDOWN_FEMALE_DAYS = 120
DEFAULT_COOLDOWN_UNSPECIFIED_DAYS = 120
MAX_CUSTOM_COOLDOWN_DAYS = 365


def local_today(city=None) -> date:
    """Return today's local date in the city's timezone (defaulting to app timezone)."""
    tz_name = getattr(city, "timezone", None) or settings.TIME_ZONE
    return datetime.now(tz=UTC).astimezone(ZoneInfo(tz_name)).date()


def policy_min_cooldown_days(sex_for_cooldown: str, city=None) -> int:
    """Return the city-configured minimum cooldown interval for the given cooldown category."""
    if sex_for_cooldown == "MALE":
        return int(getattr(city, "cooldown_male_days", DEFAULT_COOLDOWN_MALE_DAYS))
    if sex_for_cooldown == "FEMALE":
        return int(getattr(city, "cooldown_female_days", DEFAULT_COOLDOWN_FEMALE_DAYS))
    return int(getattr(city, "cooldown_unspecified_days", DEFAULT_COOLDOWN_UNSPECIFIED_DAYS))


def effective_cooldown_days(
    sex_for_cooldown: str,
    custom_cooldown_days: int | None,
    city=None,
) -> int:
    """Return the active cooldown interval, never shorter than the city policy minimum."""
    policy_min = policy_min_cooldown_days(sex_for_cooldown, city=city)
    if custom_cooldown_days is None:
        return policy_min
    return max(policy_min, int(custom_cooldown_days))


def compute_next_eligible_at(
    *,
    last_donation_at: date | None,
    eligible_after: date | None,
    sex_for_cooldown: str,
    custom_cooldown_days: int | None,
    city=None,
) -> date | None:
    """Return the later of the donation-cooldown date and generic deferral date, if any."""
    candidates: list[date] = []
    if last_donation_at is not None:
        interval = effective_cooldown_days(
            sex_for_cooldown,
            custom_cooldown_days,
            city=city,
        )
        candidates.append(last_donation_at + timedelta(days=interval))
    if eligible_after is not None:
        candidates.append(eligible_after)
    return max(candidates) if candidates else None


def evaluate_alert_eligibility(
    profile,
    *,
    today: date | None = None,
) -> tuple[bool, list[str]]:
    """Evaluate whether a donor can currently receive urgent blood-request alerts."""
    ref_today = today or local_today(profile.city)
    reasons: list[str] = []

    if profile.city_id is None or (profile.city is not None and not profile.city.is_active):
        reasons.append("city_required")
    if profile.consented_at is None:
        reasons.append("consent_required")
    if profile.location_home is None:
        reasons.append("location_required")
    if profile.blood_group == "UNKNOWN":
        reasons.append("blood_group_unknown")
    if not profile.is_available:
        reasons.append("unavailable")
    if profile.next_eligible_at is not None and profile.next_eligible_at > ref_today:
        reasons.append("cooldown_or_deferral_active")

    return (len(reasons) == 0, reasons)
