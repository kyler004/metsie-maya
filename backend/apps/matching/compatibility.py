"""ABO/Rh whole-blood/RBC compatibility matrix and expanding-wave planning helpers."""

from __future__ import annotations

from apps.cities.models import default_wave_radii_km
from apps.matching.models import MatchMode

COMPATIBLE_DONOR_GROUPS: dict[str, tuple[str, ...]] = {
    "O-": ("O-",),
    "O+": ("O+", "O-"),
    "A-": ("A-", "O-"),
    "A+": ("A+", "A-", "O+", "O-"),
    "B-": ("B-", "O-"),
    "B+": ("B+", "B-", "O+", "O-"),
    "AB-": ("AB-", "A-", "B-", "O-"),
    "AB+": ("AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-"),
}

_WAVE_CEILINGS: dict[int, int] = {
    1: 200,
    2: 400,
}
_DEFAULT_WAVE_CEILING = 500
_MIN_WAVE_CANDIDATE_CAP = 25


def eligible_blood_groups(
    blood_group_needed: str,
    *,
    match_mode: str,
    require_isogroup_only: bool = False,
) -> tuple[str, ...]:
    """Return eligible donor blood groups for a recipient group and wave mode."""
    normalized = str(blood_group_needed).strip().upper()
    if normalized not in COMPATIBLE_DONOR_GROUPS:
        raise ValueError(f"Unsupported recipient blood group: {blood_group_needed!r}")

    if require_isogroup_only or match_mode == MatchMode.ISOGROUP:
        return (normalized,)
    if match_mode == MatchMode.COMPATIBLE:
        return COMPATIBLE_DONOR_GROUPS[normalized]
    raise ValueError(f"Unsupported match mode: {match_mode!r}")


def wave_plan_for_city(
    city,
    *,
    require_isogroup_only: bool = False,
) -> list[tuple[int, int, str]]:
    """Build 1-indexed (wave_number, radius_km, match_mode) plan from city config."""
    raw_radii = getattr(city, "wave_radii_km", None) or default_wave_radii_km()
    radii = [int(r) for r in raw_radii if int(r) >= 1]
    if not radii:
        radii = default_wave_radii_km()

    plan: list[tuple[int, int, str]] = []
    for idx, radius_km in enumerate(radii, start=1):
        mode = MatchMode.ISOGROUP if (idx == 1 or require_isogroup_only) else MatchMode.COMPATIBLE
        plan.append((idx, radius_km, mode))
    return plan


def candidate_cap_for_wave(wave_number: int, target_pledge_count: int) -> int:
    """Bound alerts dispatched per wave to avoid mass SMS blasts in dense hubs."""
    wave_idx = max(1, int(wave_number))
    ceiling = _WAVE_CEILINGS.get(wave_idx, _DEFAULT_WAVE_CEILING)
    scaled = max(_MIN_WAVE_CANDIDATE_CAP, int(target_pledge_count) * 50 * wave_idx)
    return min(ceiling, scaled)
