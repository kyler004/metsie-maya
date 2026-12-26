"""Domain services for donor onboarding, privacy-snapped locations, export, and erasure."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import OtpChallenge, RefreshToken, User, UserRole
from apps.cities.models import City
from apps.core.audit import record_audit_event
from apps.core.ratelimit import enforce_rate_limit
from apps.donors.eligibility import (
    MAX_CUSTOM_COOLDOWN_DAYS,
    compute_next_eligible_at,
    effective_cooldown_days,
    evaluate_alert_eligibility,
    local_today,
    policy_min_cooldown_days,
)
from apps.donors.geo import PRIVACY_GRID_RESOLUTION_M, snapped_point
from apps.donors.models import BloodGroupStatus, DonorProfile
from apps.donors.signals import donor_erasing, donor_export_collect


def _default_pilot_city() -> City | None:
    return City.objects.filter(slug=settings.DEFAULT_PILOT_CITY, is_active=True).first()


def get_or_create_donor_profile(user: User) -> DonorProfile:
    """Return the donor's profile (creating one linked to the active pilot city if absent)."""
    profile = DonorProfile.objects.select_related("city").filter(user=user).first()
    if profile is not None:
        return profile

    default_city = _default_pilot_city()
    profile, _created = DonorProfile.objects.get_or_create(
        user=user,
        defaults={"city": default_city},
    )
    if default_city is not None and profile.city_id == default_city.id:
        profile.city = default_city
    return profile


def update_donor_profile(
    user: User,
    data: dict[str, Any],
    *,
    ip_hash: str = "",
) -> DonorProfile:
    """Update minimal non-diagnostic donor profile, recomputing cooldown eligibility."""
    user_update_fields: list[str] = []
    if "display_name" in data:
        user.display_name = str(data.pop("display_name"))[:120]
        user_update_fields.append("display_name")
    if "preferred_locale" in data:
        user.preferred_locale = data.pop("preferred_locale")
        user_update_fields.append("preferred_locale")

    city_override = data.pop("city", None)
    consent_version = data.pop("consent_version", None)
    now = datetime.now(tz=UTC)

    with transaction.atomic():
        if user_update_fields:
            user_update_fields.append("updated_at")
            user.save(update_fields=user_update_fields)

        profile = get_or_create_donor_profile(user)
        profile = (
            DonorProfile.objects.select_for_update(of=("self",))
            .select_related("city")
            .get(user=user)
        )

        if city_override is not None:
            if not city_override.is_active:
                raise ValidationError({"city_id": "Selected city is not active."})
            profile.city = city_override

        if "blood_group" in data:
            new_group = data["blood_group"]
            if new_group != profile.blood_group:
                profile.blood_group = new_group
                # Donors cannot retain a hospital-verified badge after self-editing blood group.
                profile.blood_group_status = BloodGroupStatus.SELF_DECLARED

        if "sex_for_cooldown" in data:
            profile.sex_for_cooldown = data["sex_for_cooldown"]
        if "custom_cooldown_days" in data:
            profile.custom_cooldown_days = data["custom_cooldown_days"]
        if "last_donation_at" in data:
            profile.last_donation_at = data["last_donation_at"]
        if "eligible_after" in data:
            profile.eligible_after = data["eligible_after"]
        if "push_opt_in" in data:
            profile.push_opt_in = data["push_opt_in"]
        if "sms_opt_in" in data:
            profile.sms_opt_in = data["sms_opt_in"]

        # Validate cooldown bounds and date sanity against city policy.
        min_days = policy_min_cooldown_days(profile.sex_for_cooldown, city=profile.city)
        if profile.custom_cooldown_days is not None:
            if profile.custom_cooldown_days < min_days:
                raise ValidationError(
                    {
                        "custom_cooldown_days": (
                            f"Custom cooldown must be at least {min_days} days "
                            f"for the selected policy category."
                        )
                    }
                )
            if profile.custom_cooldown_days > MAX_CUSTOM_COOLDOWN_DAYS:
                raise ValidationError(
                    {
                        "custom_cooldown_days": (
                            f"Custom cooldown cannot exceed {MAX_CUSTOM_COOLDOWN_DAYS} days."
                        )
                    }
                )

        today = local_today(profile.city)
        if profile.last_donation_at is not None and profile.last_donation_at > today:
            raise ValidationError(
                {"last_donation_at": "Last donation date cannot be in the future."}
            )

        if consent_version:
            cleaned_version = str(consent_version).strip()[:32]
            if cleaned_version and (
                cleaned_version != profile.consent_version or profile.consented_at is None
            ):
                profile.consent_version = cleaned_version
                profile.consented_at = now

        profile.next_eligible_at = compute_next_eligible_at(
            last_donation_at=profile.last_donation_at,
            eligible_after=profile.eligible_after,
            sex_for_cooldown=profile.sex_for_cooldown,
            custom_cooldown_days=profile.custom_cooldown_days,
            city=profile.city,
        )
        profile.save()

        metadata: dict[str, Any] = {"outcome": "updated"}
        if profile.city is not None:
            metadata["city_slug"] = profile.city.slug
        if profile.consent_version:
            metadata["consent_version"] = profile.consent_version

        record_audit_event(
            action="donor.profile.updated",
            actor=user,
            target_type="donor_profile",
            target_id=str(user.id),
            metadata=metadata,
            ip_hash=ip_hash,
        )

    return profile


def set_donor_availability(
    user: User,
    *,
    is_available: bool,
    ip_hash: str = "",
) -> DonorProfile:
    """Toggle donor alert availability, gating opt-in on active city, consent, and home pin."""
    with transaction.atomic():
        get_or_create_donor_profile(user)
        profile = (
            DonorProfile.objects.select_for_update(of=("self",))
            .select_related("city")
            .get(user=user)
        )

        if is_available:
            missing: list[str] = []
            if profile.city_id is None or (profile.city is not None and not profile.city.is_active):
                missing.append("active_city")
            if profile.consented_at is None:
                missing.append("consent")
            if profile.location_home is None:
                missing.append("home_pin")
            if missing:
                raise ValidationError(
                    {
                        "is_available": (
                            "Complete required onboarding steps before enabling alerts."
                        ),
                        "missing": missing,
                    }
                )

        profile.is_available = is_available
        profile.save(update_fields=["is_available", "updated_at"])

        record_audit_event(
            action="donor.availability.updated",
            actor=user,
            target_type="donor_profile",
            target_id=str(user.id),
            metadata={"is_available": is_available},
            ip_hash=ip_hash,
        )

    return profile


def update_donor_location(
    user: User,
    *,
    home_lat: float | None = None,
    home_lng: float | None = None,
    work_lat: float | None = None,
    work_lng: float | None = None,
    clear_work: bool = False,
    ip_hash: str = "",
) -> DonorProfile:
    """Snap coordinates server-side to the ~330 m privacy grid before saving to PostGIS."""
    now = datetime.now(tz=UTC)
    home_pt = (
        snapped_point(home_lat, home_lng) if home_lat is not None and home_lng is not None else None
    )
    work_pt = (
        snapped_point(work_lat, work_lng) if work_lat is not None and work_lng is not None else None
    )

    with transaction.atomic():
        get_or_create_donor_profile(user)
        profile = (
            DonorProfile.objects.select_for_update(of=("self",))
            .select_related("city")
            .get(user=user)
        )

        update_fields = ["location_updated_at", "updated_at"]
        if home_pt is not None:
            profile.location_home = home_pt
            update_fields.append("location_home")
        if clear_work:
            profile.location_work = None
            update_fields.append("location_work")
        elif work_pt is not None:
            profile.location_work = work_pt
            update_fields.append("location_work")

        profile.location_updated_at = now
        profile.save(update_fields=update_fields)

        record_audit_event(
            action="donor.location.updated",
            actor=user,
            target_type="donor_profile",
            target_id=str(user.id),
            metadata={"has_work_pin": profile.location_work is not None},
            ip_hash=ip_hash,
        )

    return profile


def export_donor_data(user: User, *, ip_hash: str = "") -> dict[str, Any]:
    """Export the authenticated donor's own stored data as structured JSON (rate-limited)."""
    enforce_rate_limit(f"donor_export:user:{user.id}", limit=5, window_seconds=3600)

    profile = get_or_create_donor_profile(user)
    eligible, reasons = evaluate_alert_eligibility(profile)
    eff_cooldown = effective_cooldown_days(
        profile.sex_for_cooldown,
        profile.custom_cooldown_days,
        city=profile.city,
    )

    sections: dict[str, list[dict[str, Any]]] = {
        "alerts": [],
        "pledges": [],
        "donations": [],
    }
    for _receiver, response in donor_export_collect.send(sender=User, user=user):
        if isinstance(response, dict):
            for key in ("alerts", "pledges", "donations"):
                items = response.get(key)
                if isinstance(items, list):
                    sections[key].extend(items)

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "exported_at": datetime.now(tz=UTC).isoformat(),
        "account": {
            "id": str(user.id),
            "role": user.role,
            "display_name": user.display_name,
            "preferred_locale": user.preferred_locale,
            "phone": user.get_phone(),
            "created_at": user.created_at.isoformat(),
        },
        "profile": {
            "city_slug": profile.city.slug if profile.city else None,
            "blood_group": profile.blood_group,
            "blood_group_status": profile.blood_group_status,
            "sex_for_cooldown": profile.sex_for_cooldown,
            "custom_cooldown_days": profile.custom_cooldown_days,
            "effective_cooldown_days": eff_cooldown,
            "last_donation_at": (
                profile.last_donation_at.isoformat() if profile.last_donation_at else None
            ),
            "eligible_after": (
                profile.eligible_after.isoformat() if profile.eligible_after else None
            ),
            "next_eligible_at": (
                profile.next_eligible_at.isoformat() if profile.next_eligible_at else None
            ),
            "is_available": profile.is_available,
            "eligible_for_urgent_alerts": eligible,
            "ineligibility_reasons": reasons,
            "home_lat": round(float(profile.location_home.y), 6) if profile.location_home else None,
            "home_lng": round(float(profile.location_home.x), 6) if profile.location_home else None,
            "work_lat": round(float(profile.location_work.y), 6) if profile.location_work else None,
            "work_lng": round(float(profile.location_work.x), 6) if profile.location_work else None,
            "grid_resolution_m": PRIVACY_GRID_RESOLUTION_M,
            "location_updated_at": (
                profile.location_updated_at.isoformat() if profile.location_updated_at else None
            ),
            "push_opt_in": profile.push_opt_in,
            "sms_opt_in": profile.sms_opt_in,
            "consent_version": profile.consent_version,
            "consented_at": profile.consented_at.isoformat() if profile.consented_at else None,
        },
        "alerts": sections["alerts"],
        "pledges": sections["pledges"],
        "donations": sections["donations"],
    }

    record_audit_event(
        action="donor.data.exported",
        actor=user,
        target_type="donor_profile",
        target_id=str(user.id),
        metadata={"outcome": "exported"},
        ip_hash=ip_hash,
    )
    return payload


def erase_donor_account(user: User, *, ip_hash: str = "") -> None:
    """Irreversibly erase donor PII, profile, coordinates, OTPs, and refresh tokens."""
    enforce_rate_limit(f"donor_erase:user:{user.id}", limit=3, window_seconds=3600)
    now = datetime.now(tz=UTC)

    with transaction.atomic():
        locked_user = User.objects.select_for_update().get(id=user.id)
        old_phone_bidx = locked_user.phone_bidx

        # Allow downstream apps (requests, notifications) to cancel pledges / unlink donations.
        donor_erasing.send(sender=User, user=locked_user, now=now)

        DonorProfile.objects.filter(user=locked_user).delete()
        RefreshToken.objects.filter(user=locked_user).delete()
        if old_phone_bidx:
            OtpChallenge.objects.filter(phone_bidx=old_phone_bidx).delete()

        locked_user.phone_enc = None
        locked_user.phone_bidx = None
        locked_user.email_enc = None
        locked_user.email_bidx = None
        locked_user.display_name = ""
        locked_user.totp_secret_enc = None
        locked_user.mfa_enabled = False
        locked_user.is_active = False
        locked_user.deleted_at = now
        locked_user.set_unusable_password()
        locked_user.save(
            update_fields=[
                "phone_enc",
                "phone_bidx",
                "email_enc",
                "email_bidx",
                "display_name",
                "totp_secret_enc",
                "mfa_enabled",
                "is_active",
                "deleted_at",
                "password",
                "updated_at",
            ]
        )

        record_audit_event(
            action="donor.account.erased",
            actor_id=locked_user.id,
            actor_role=UserRole.DONOR,
            target_type="user",
            target_id=str(locked_user.id),
            metadata={"outcome": "erased"},
            ip_hash=ip_hash,
        )
