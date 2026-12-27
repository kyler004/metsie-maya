"""Domain services for family tickets, hospital requests, pledges, check-in, and donations."""

from __future__ import annotations

import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ValidationError

from apps.accounts.models import LocaleChoice, OtpChallenge, OtpPurpose, User
from apps.accounts.tokens import decode_jwt, mint_family_submit_token
from apps.cities.models import Hospital, HospitalStatus
from apps.core.audit import record_audit_event
from apps.core.crypto import (
    blind_index,
    encrypt_value,
    generate_checkin_code,
    hash_checkin_code,
    hash_otp_code,
    hash_token_sha256,
    normalize_phone_e164,
)
from apps.core.ratelimit import enforce_rate_limit
from apps.donors.eligibility import compute_next_eligible_at, local_today
from apps.donors.geo import distance_band_km
from apps.donors.models import BloodGroup, BloodGroupStatus, DonorProfile
from apps.notifications.sms import get_sms_provider
from apps.requests.models import (
    ACTIVE_PLEDGE_STATUSES,
    BloodRequest,
    Donation,
    DonorPledge,
    PledgeStatus,
    RequestSource,
    RequestStatus,
    RequestUrgency,
)
from apps.requests.signals import request_activated, request_closed

URGENCY_TTL_HOURS: dict[str, int] = {
    RequestUrgency.CRITICAL: 6,
    RequestUrgency.URGENT: 24,
    RequestUrgency.PLANNED: 72,
}
FAMILY_REVIEW_TTL_HOURS = 24
MAX_EXTEND_HOURS_FROM_NOW = 72


class RequestStateError(APIException):
    """Raised on invalid BloodRequest state transitions."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "request_invalid_state"
    default_detail = "Blood request cannot transition to the requested state."


class PledgeConflictError(APIException):
    """Raised on conflicting pledge, check-in PIN, or site deferral operations."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "pledge_conflict"
    default_detail = "Pledge cannot be processed in the current state."


@dataclass(frozen=True)
class FamilyOtpRequestResult:
    challenge_id: uuid.UUID
    expires_in_seconds: int


@dataclass(frozen=True)
class FamilyOtpVerifyResult:
    family_submit_token: str
    expires_in_seconds: int


@dataclass(frozen=True)
class PledgeCreatedResult:
    pledge: DonorPledge
    checkin_code: str
    qr_payload: str


def _target_pledges(units_needed: int, multiplier: int) -> int:
    return max(int(units_needed), int(units_needed) * max(1, int(multiplier)))


def _format_family_otp_sms(code: str, locale: str) -> str:
    minutes = max(1, int(settings.OTP_TTL_SECONDS) // 60)
    if locale == LocaleChoice.EN:
        return (
            f"[Metsié-Maya] Your family request verification code is {code}. "
            f"Valid for {minutes} min."
        )
    return f"[Metsié-Maya] Votre code pour la demande familiale est {code}. Valide {minutes} min."


def _extract_pin_for_request(raw_input: str, *, request_id: uuid.UUID) -> str:
    """Accept either a bare check-in PIN (XXXX-XXXX) or a QR payload (MM1:<uuid>:<PIN>)."""
    cleaned = raw_input.strip()
    if cleaned.upper().startswith("MM1:"):
        parts = cleaned.split(":", 2)
        if len(parts) != 3 or parts[1].strip().lower() != str(request_id).lower():
            raise PledgeConflictError(
                "Invalid check-in code for this request.",
                code="invalid_checkin_code",
            )
        return parts[2].strip()
    return cleaned


def _donor_distance_band(profile: DonorProfile, hospital: Hospital) -> str:
    """Compute a coarse privacy-preserving distance band inside PostGIS (never returns coords)."""
    if profile.location_home is None and profile.location_work is None:
        return ""

    qs = DonorProfile.objects.filter(pk=profile.pk)
    if profile.location_home is not None:
        qs = qs.annotate(dist_home=Distance("location_home", hospital.location))
    if profile.location_work is not None:
        qs = qs.annotate(dist_work=Distance("location_work", hospital.location))
    row = qs.values(
        *(["dist_home"] if profile.location_home is not None else []),
        *(["dist_work"] if profile.location_work is not None else []),
    ).first()
    if not row:
        return ""

    candidates: list[float] = []
    if row.get("dist_home") is not None:
        candidates.append(float(row["dist_home"].m))
    if row.get("dist_work") is not None:
        candidates.append(float(row["dist_work"].m))
    if not candidates:
        return ""
    return distance_band_km(min(candidates))


def request_family_otp(
    raw_phone: str,
    *,
    locale: str = LocaleChoice.FR,
    ip_hash: str = "",
) -> FamilyOtpRequestResult:
    """Issue a short-lived SMS OTP challenge for unauthenticated family ticket submission."""
    normalized_phone = normalize_phone_e164(raw_phone)
    phone_bidx = blind_index(normalized_phone, purpose="phone")
    resolved_locale = locale if locale in {LocaleChoice.FR, LocaleChoice.EN} else LocaleChoice.FR

    enforce_rate_limit(f"fam_otp_req:phone:{phone_bidx}", limit=3, window_seconds=600)
    if ip_hash:
        enforce_rate_limit(f"fam_otp_req:ip:{ip_hash}", limit=10, window_seconds=600)

    ttl = int(settings.OTP_TTL_SECONDS)
    now = datetime.now(tz=UTC)
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = uuid.uuid4()

    with transaction.atomic():
        challenge = OtpChallenge.objects.create(
            id=challenge_id,
            phone_bidx=phone_bidx,
            purpose=OtpPurpose.FAMILY_TICKET,
            code_hash=hash_otp_code(code, challenge_id=str(challenge_id)),
            max_attempts=int(settings.OTP_MAX_ATTEMPTS),
            expires_at=now + timedelta(seconds=ttl),
        )
        record_audit_event(
            action="family.otp.requested",
            target_type="otp_challenge",
            target_id=str(challenge.id),
            metadata={
                "purpose": OtpPurpose.FAMILY_TICKET,
                "locale": resolved_locale,
                "channel": "sms",
            },
            ip_hash=ip_hash,
        )

    get_sms_provider().send_sms(
        to_e164=normalized_phone,
        body=_format_family_otp_sms(code, resolved_locale),
        idempotency_key=f"fam_otp:{challenge_id}",
    )
    return FamilyOtpRequestResult(challenge_id=challenge_id, expires_in_seconds=ttl)


def verify_family_otp(
    *,
    challenge_id: uuid.UUID,
    raw_phone: str,
    code: str,
    ip_hash: str = "",
) -> FamilyOtpVerifyResult:
    """Verify a family OTP challenge (committing failed attempts before raising 401)."""
    if ip_hash:
        enforce_rate_limit(f"fam_otp_ver:ip:{ip_hash}", limit=15, window_seconds=600)

    normalized_phone = normalize_phone_e164(raw_phone)
    phone_bidx = blind_index(normalized_phone, purpose="phone")
    now = datetime.now(tz=UTC)

    error_exc: AuthenticationFailed | None = None
    result: FamilyOtpVerifyResult | None = None

    with transaction.atomic():
        challenge = (
            OtpChallenge.objects.select_for_update()
            .filter(id=challenge_id, purpose=OtpPurpose.FAMILY_TICKET)
            .first()
        )
        if challenge is None or not hmac.compare_digest(challenge.phone_bidx, phone_bidx):
            error_exc = AuthenticationFailed("Invalid verification code.", code="otp_invalid")
        elif challenge.consumed_at is not None:
            error_exc = AuthenticationFailed("Verification code already used.", code="otp_consumed")
        elif challenge.expires_at <= now:
            error_exc = AuthenticationFailed("Verification code expired.", code="otp_expired")
        elif challenge.attempts >= challenge.max_attempts:
            error_exc = AuthenticationFailed("Too many invalid attempts.", code="otp_locked")
        else:
            expected_hash = hash_otp_code(code, challenge_id=str(challenge.id))
            if not hmac.compare_digest(challenge.code_hash, expected_hash):
                challenge.attempts += 1
                challenge.save(update_fields=["attempts"])
                record_audit_event(
                    action="family.otp.failed",
                    target_type="otp_challenge",
                    target_id=str(challenge.id),
                    metadata={
                        "purpose": OtpPurpose.FAMILY_TICKET,
                        "attempts": challenge.attempts,
                    },
                    ip_hash=ip_hash,
                )
                if challenge.attempts >= challenge.max_attempts:
                    error_exc = AuthenticationFailed(
                        "Too many invalid attempts.", code="otp_locked"
                    )
                else:
                    error_exc = AuthenticationFailed(
                        "Invalid verification code.", code="otp_invalid"
                    )
            else:
                challenge.consumed_at = now
                challenge.save(update_fields=["consumed_at"])
                submit_token = mint_family_submit_token(phone_bidx)
                record_audit_event(
                    action="family.otp.verified",
                    target_type="otp_challenge",
                    target_id=str(challenge.id),
                    metadata={"purpose": OtpPurpose.FAMILY_TICKET, "outcome": "ok"},
                    ip_hash=ip_hash,
                )
                result = FamilyOtpVerifyResult(
                    family_submit_token=submit_token,
                    expires_in_seconds=int(settings.FAMILY_SUBMIT_TTL_SECONDS),
                )

    if error_exc is not None:
        raise error_exc
    assert result is not None
    return result


def validate_family_submission_proof(
    *,
    family_submit_token: str,
    raw_phone: str,
) -> tuple[str, str]:
    """Validate family JWT proof token and confirm it matches the normalized phone."""
    claims = decode_jwt(family_submit_token, expected_type="family_submit")
    normalized_phone = normalize_phone_e164(raw_phone)
    phone_bidx = blind_index(normalized_phone, purpose="phone")
    claimed_bidx = str(claims.get("phone_bidx", ""))
    if not claimed_bidx or not hmac.compare_digest(claimed_bidx, phone_bidx):
        raise AuthenticationFailed(
            "Submission token does not match the provided phone number.",
            code="phone_mismatch",
        )
    return normalized_phone, phone_bidx


def submit_family_ticket(
    *,
    normalized_phone: str,
    phone_bidx: str,
    hospital_id: uuid.UUID,
    blood_group_needed: str,
    units_needed: int,
    urgency: str,
    ward_bed_ref: str = "",
    notes_public: str = "",
    ip_hash: str = "",
) -> tuple[BloodRequest, str]:
    """Create a pending family ticket and return the opaque 256-bit tracking token once."""
    enforce_rate_limit(f"fam_ticket:phone:{phone_bidx}", limit=3, window_seconds=3600)
    if ip_hash:
        enforce_rate_limit(f"fam_ticket:ip:{ip_hash}", limit=10, window_seconds=3600)

    hospital = (
        Hospital.objects.select_related("city")
        .filter(
            id=hospital_id,
            status=HospitalStatus.VERIFIED,
            city__is_active=True,
        )
        .first()
    )
    if hospital is None:
        raise ValidationError(
            {"hospital_id": "Selected hospital is not verified or its city is inactive."}
        )

    now = datetime.now(tz=UTC)
    raw_tracking_token = secrets.token_urlsafe(32)
    token_hash = hash_token_sha256(raw_tracking_token)

    req = BloodRequest.objects.create(
        city=hospital.city,
        hospital=hospital,
        source=RequestSource.FAMILY,
        status=RequestStatus.PENDING_HOSPITAL_APPROVAL,
        urgency=urgency,
        blood_group_needed=blood_group_needed,
        units_needed=units_needed,
        target_pledge_count=_target_pledges(units_needed, hospital.city.default_pledge_multiplier),
        ward_bed_ref=ward_bed_ref.strip()[:64],
        notes_public=notes_public.strip()[:280],
        family_phone_enc=encrypt_value(normalized_phone, aad="blood_requests.family_phone"),
        family_phone_bidx=phone_bidx,
        tracking_token_hash=token_hash,
        expires_at=now + timedelta(hours=FAMILY_REVIEW_TTL_HOURS),
    )
    record_audit_event(
        action="family.ticket.submitted",
        hospital_id=hospital.id,
        target_type="blood_request",
        target_id=str(req.id),
        metadata={
            "source": RequestSource.FAMILY,
            "urgency": urgency,
            "blood_group": blood_group_needed,
            "units_needed": units_needed,
        },
        ip_hash=ip_hash,
    )
    return req, raw_tracking_token


def get_tracked_family_ticket(raw_token: str, *, ip_hash: str = "") -> BloodRequest:
    """Resolve an opaque 256-bit family tracking token without leaking any PII."""
    if ip_hash:
        enforce_rate_limit(f"fam_track:ip:{ip_hash}", limit=60, window_seconds=60)
    token = raw_token.strip()
    if len(token) < 16 or len(token) > 128:
        raise NotFound("Tracking ticket not found.")
    token_hash = hash_token_sha256(token)
    req = (
        BloodRequest.objects.select_related("hospital", "city")
        .filter(tracking_token_hash=token_hash)
        .first()
    )
    if req is None:
        raise NotFound("Tracking ticket not found.")
    return req


def get_hospital_summary(staff_user: User) -> dict[str, int]:
    """Return denormalized aggregate counters for the authenticated staff member's hospital."""
    stats = BloodRequest.objects.filter(hospital_id=staff_user.hospital_id).aggregate(
        pending_approval_count=Count(
            "id",
            filter=Q(status=RequestStatus.PENDING_HOSPITAL_APPROVAL),
        ),
        active_requests_count=Count(
            "id",
            filter=Q(status=RequestStatus.ACTIVE),
        ),
        paused_requests_count=Count(
            "id",
            filter=Q(status=RequestStatus.PAUSED_TARGET_MET),
        ),
        fulfilled_requests_count=Count(
            "id",
            filter=Q(status=RequestStatus.FULFILLED),
        ),
        total_active_pledges=Sum("active_pledge_count"),
        total_completed_donations=Sum("completed_donation_count"),
    )
    return {k: int(v or 0) for k, v in stats.items()}


def create_hospital_request(
    staff_user: User,
    data: dict[str, Any],
    *,
    ip_hash: str = "",
) -> BloodRequest:
    """Create and immediately activate a direct urgent request scoped to staff_user.hospital."""
    hospital = Hospital.objects.select_related("city").get(id=staff_user.hospital_id)
    now = datetime.now(tz=UTC)
    urgency = data["urgency"]
    units_needed = int(data["units_needed"])

    with transaction.atomic():
        req = BloodRequest.objects.create(
            city=hospital.city,
            hospital=hospital,
            source=RequestSource.HOSPITAL,
            status=RequestStatus.ACTIVE,
            urgency=urgency,
            blood_group_needed=data["blood_group_needed"],
            units_needed=units_needed,
            target_pledge_count=_target_pledges(
                units_needed, hospital.city.default_pledge_multiplier
            ),
            require_isogroup_only=bool(data.get("require_isogroup_only", False)),
            ward_bed_ref=str(data.get("ward_bed_ref", "")).strip()[:64],
            notes_public=str(data.get("notes_public", "")).strip()[:280],
            created_by_staff=staff_user,
            approved_by_staff=staff_user,
            approved_at=now,
            next_wave_at=now,
            expires_at=now + timedelta(hours=URGENCY_TTL_HOURS[urgency]),
        )
        record_audit_event(
            action="hospital.request.created",
            actor=staff_user,
            target_type="blood_request",
            target_id=str(req.id),
            metadata={
                "source": RequestSource.HOSPITAL,
                "status": RequestStatus.ACTIVE,
                "urgency": urgency,
                "blood_group": req.blood_group_needed,
                "units_needed": units_needed,
            },
            ip_hash=ip_hash,
        )
        rid = req.id
        transaction.on_commit(
            lambda request_id=rid: request_activated.send(
                sender=BloodRequest,
                request_id=request_id,
                reason="hospital_created",
            )
        )
    return req


def approve_family_ticket(
    staff_user: User,
    request_id: uuid.UUID,
    overrides: dict[str, Any],
    *,
    ip_hash: str = "",
) -> BloodRequest:
    """Approve a pending family ticket (with optional desk overrides) and activate it."""
    now = datetime.now(tz=UTC)
    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update(of=("self",))
            .select_related("hospital", "hospital__city")
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status != RequestStatus.PENDING_HOSPITAL_APPROVAL:
            raise RequestStateError(
                "Only pending family tickets can be approved.",
                code="request_not_pending",
            )

        if "blood_group_needed" in overrides:
            req.blood_group_needed = overrides["blood_group_needed"]
        if "units_needed" in overrides:
            req.units_needed = int(overrides["units_needed"])
        if "urgency" in overrides:
            req.urgency = overrides["urgency"]
        if "require_isogroup_only" in overrides:
            req.require_isogroup_only = bool(overrides["require_isogroup_only"])
        if "ward_bed_ref" in overrides:
            req.ward_bed_ref = str(overrides["ward_bed_ref"]).strip()[:64]
        if "notes_public" in overrides:
            req.notes_public = str(overrides["notes_public"]).strip()[:280]

        req.target_pledge_count = _target_pledges(
            req.units_needed,
            req.hospital.city.default_pledge_multiplier,
        )
        req.status = RequestStatus.ACTIVE
        req.approved_by_staff = staff_user
        req.approved_at = now
        req.next_wave_at = now
        req.expires_at = now + timedelta(hours=URGENCY_TTL_HOURS[req.urgency])
        req.save()

        record_audit_event(
            action="hospital.ticket.approved",
            actor=staff_user,
            target_type="blood_request",
            target_id=str(req.id),
            metadata={
                "source": req.source,
                "previous_status": RequestStatus.PENDING_HOSPITAL_APPROVAL,
                "status": RequestStatus.ACTIVE,
                "urgency": req.urgency,
                "blood_group": req.blood_group_needed,
                "units_needed": req.units_needed,
            },
            ip_hash=ip_hash,
        )
        rid = req.id
        transaction.on_commit(
            lambda request_id=rid: request_activated.send(
                sender=BloodRequest,
                request_id=request_id,
                reason="family_approved",
            )
        )
    return req


def reject_family_ticket(
    staff_user: User,
    request_id: uuid.UUID,
    *,
    reason: str,
    ip_hash: str = "",
) -> BloodRequest:
    """Reject a pending family ticket with a recorded non-clinical reason."""
    now = datetime.now(tz=UTC)
    cleaned_reason = reason.strip()[:240]
    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update()
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status != RequestStatus.PENDING_HOSPITAL_APPROVAL:
            raise RequestStateError(
                "Only pending family tickets can be rejected.",
                code="request_not_pending",
            )

        req.status = RequestStatus.REJECTED
        req.rejection_reason = cleaned_reason
        req.closed_at = now
        req.next_wave_at = None
        req.save(
            update_fields=["status", "rejection_reason", "closed_at", "next_wave_at", "updated_at"]
        )

        record_audit_event(
            action="hospital.ticket.rejected",
            actor=staff_user,
            target_type="blood_request",
            target_id=str(req.id),
            metadata={
                "previous_status": RequestStatus.PENDING_HOSPITAL_APPROVAL,
                "status": RequestStatus.REJECTED,
                "reason": cleaned_reason,
            },
            ip_hash=ip_hash,
        )
        rid = req.id
        transaction.on_commit(
            lambda request_id=rid: request_closed.send(
                sender=BloodRequest,
                request_id=request_id,
                status=RequestStatus.REJECTED,
            )
        )
    return req


def extend_hospital_request(
    staff_user: User,
    request_id: uuid.UUID,
    *,
    extend_hours: int,
    ip_hash: str = "",
) -> BloodRequest:
    """Extend an active or paused request's expiry window, capped at now + 72h."""
    now = datetime.now(tz=UTC)
    cap = now + timedelta(hours=MAX_EXTEND_HOURS_FROM_NOW)
    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update()
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status not in (RequestStatus.ACTIVE, RequestStatus.PAUSED_TARGET_MET):
            raise RequestStateError(
                "Only active or paused requests can be extended.",
                code="request_not_extendable",
            )

        base = max(req.expires_at, now)
        req.expires_at = min(base + timedelta(hours=int(extend_hours)), cap)
        req.save(update_fields=["expires_at", "updated_at"])

        record_audit_event(
            action="hospital.request.extended",
            actor=staff_user,
            target_type="blood_request",
            target_id=str(req.id),
            metadata={
                "status": req.status,
                "extend_hours": int(extend_hours),
            },
            ip_hash=ip_hash,
        )
    return req


def close_or_fulfill_request(
    staff_user: User,
    request_id: uuid.UUID,
    *,
    target_status: str,
    ip_hash: str = "",
) -> BloodRequest:
    """Transition an open request to FULFILLED or CLOSED and emit request_closed on commit."""
    if target_status not in (RequestStatus.FULFILLED, RequestStatus.CLOSED):
        raise ValueError(f"Unsupported terminal status: {target_status!r}")
    now = datetime.now(tz=UTC)
    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update()
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status not in (RequestStatus.ACTIVE, RequestStatus.PAUSED_TARGET_MET):
            raise RequestStateError(
                "Only active or paused requests can be closed or fulfilled.",
                code="request_not_open",
            )

        prev_status = req.status
        req.status = target_status
        req.closed_at = now
        req.next_wave_at = None
        req.save(update_fields=["status", "closed_at", "next_wave_at", "updated_at"])

        action = (
            "hospital.request.fulfilled"
            if target_status == RequestStatus.FULFILLED
            else "hospital.request.closed"
        )
        record_audit_event(
            action=action,
            actor=staff_user,
            target_type="blood_request",
            target_id=str(req.id),
            metadata={
                "previous_status": prev_status,
                "status": target_status,
                "pledge_count": req.active_pledge_count,
            },
            ip_hash=ip_hash,
        )
        rid = req.id
        transaction.on_commit(
            lambda request_id=rid, st=target_status: request_closed.send(
                sender=BloodRequest,
                request_id=request_id,
                status=st,
            )
        )
    return req


def create_donor_pledge(
    user: User,
    request_id: uuid.UUID,
    *,
    self_check_confirmed: bool,
    ip_hash: str = "",
) -> PledgeCreatedResult:
    """Create a donor pledge, generate a one-time PIN/QR, and pause request if target is met."""
    if not self_check_confirmed:
        raise ValidationError(
            {"self_check_confirmed": "You must confirm the quick eligibility self-check."}
        )

    profile = DonorProfile.objects.select_related("city").filter(user=user).first()
    if profile is None or profile.consented_at is None:
        raise PledgeConflictError(
            "Complete donor onboarding and consent before pledging.",
            code="donor_onboarding_incomplete",
        )
    if profile.blood_group == BloodGroup.UNKNOWN:
        raise PledgeConflictError(
            "Set your blood group before pledging.",
            code="donor_blood_group_unknown",
        )

    now = datetime.now(tz=UTC)

    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update(of=("self",))
            .select_related("hospital", "city")
            .filter(id=request_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status != RequestStatus.ACTIVE or req.expires_at <= now:
            raise RequestStateError(
                "This request is not currently accepting pledges.",
                code="request_not_active",
            )

        ref_today = local_today(req.city)
        if profile.next_eligible_at is not None and profile.next_eligible_at > ref_today:
            raise PledgeConflictError(
                "You are currently within a cooldown or temporary deferral period.",
                code="donor_in_cooldown",
            )

        already_exists = DonorPledge.objects.filter(
            request=req,
            donor=user,
            status__in=[
                PledgeStatus.PLEDGED,
                PledgeStatus.CHECKED_IN,
                PledgeStatus.DONATED,
            ],
        ).exists()
        if already_exists:
            raise PledgeConflictError(
                "You already have an active or completed pledge for this request.",
                code="pledge_already_exists",
            )

        raw_code = generate_checkin_code()
        code_hash = hash_checkin_code(raw_code, request_id=str(req.id))
        band = _donor_distance_band(profile, req.hospital)

        try:
            pledge = DonorPledge.objects.create(
                request=req,
                donor=user,
                donor_alias=(user.display_name or "Donor")[:120],
                blood_group_snapshot=profile.blood_group,
                blood_group_status_snapshot=profile.blood_group_status,
                distance_band=band,
                status=PledgeStatus.PLEDGED,
                checkin_code_hash=code_hash,
                checkin_expires_at=req.expires_at,
                self_check_confirmed_at=now,
            )
        except IntegrityError as exc:
            raise PledgeConflictError(
                "You already have an active or completed pledge for this request.",
                code="pledge_already_exists",
            ) from exc

        req.active_pledge_count += 1
        update_fields = ["active_pledge_count", "updated_at"]
        if req.active_pledge_count >= req.target_pledge_count:
            req.status = RequestStatus.PAUSED_TARGET_MET
            req.next_wave_at = None
            update_fields.extend(["status", "next_wave_at"])
        req.save(update_fields=update_fields)

        record_audit_event(
            action="donor.pledge.created",
            actor=user,
            hospital_id=req.hospital_id,
            target_type="donor_pledge",
            target_id=str(pledge.id),
            metadata={
                "blood_group": profile.blood_group,
                "status": req.status,
                "pledge_count": req.active_pledge_count,
            },
            ip_hash=ip_hash,
        )

    pledge.request = req
    return PledgeCreatedResult(
        pledge=pledge,
        checkin_code=raw_code,
        qr_payload=f"MM1:{req.id}:{raw_code}",
    )


def cancel_donor_pledge(
    user: User,
    pledge_id: uuid.UUID,
    *,
    ip_hash: str = "",
) -> DonorPledge:
    """Cancel a donor's active pledge and reopen the request if unexpired and below target."""
    now = datetime.now(tz=UTC)
    ref = DonorPledge.objects.filter(id=pledge_id, donor=user).only("id", "request_id").first()
    if ref is None:
        raise NotFound("Pledge not found.")

    with transaction.atomic():
        # Lock BloodRequest before DonorPledge to match create/check-in lock ordering.
        req = BloodRequest.objects.select_for_update().get(id=ref.request_id)
        pledge = DonorPledge.objects.select_for_update().filter(id=pledge_id, donor=user).first()
        if pledge is None:
            raise NotFound("Pledge not found.")
        if pledge.status not in ACTIVE_PLEDGE_STATUSES:
            raise PledgeConflictError(
                "Only active pledges can be cancelled.",
                code="pledge_not_cancellable",
            )

        pledge.status = PledgeStatus.CANCELLED
        pledge.checkin_code_hash = ""
        pledge.save(update_fields=["status", "checkin_code_hash", "updated_at"])

        req.active_pledge_count = max(0, req.active_pledge_count - 1)
        update_fields = ["active_pledge_count", "updated_at"]
        reopened = False
        if (
            req.status == RequestStatus.PAUSED_TARGET_MET
            and req.expires_at > now
            and req.active_pledge_count < req.target_pledge_count
        ):
            req.status = RequestStatus.ACTIVE
            req.next_wave_at = now
            update_fields.extend(["status", "next_wave_at"])
            reopened = True
        req.save(update_fields=update_fields)

        record_audit_event(
            action="donor.pledge.cancelled",
            actor=user,
            hospital_id=req.hospital_id,
            target_type="donor_pledge",
            target_id=str(pledge.id),
            metadata={
                "status": req.status,
                "pledge_count": req.active_pledge_count,
            },
            ip_hash=ip_hash,
        )
        if reopened:
            rid = req.id
            transaction.on_commit(
                lambda request_id=rid: request_activated.send(
                    sender=BloodRequest,
                    request_id=request_id,
                    reason="pledge_cancelled",
                )
            )

    pledge.request = req
    return pledge


def checkin_and_complete_donation(
    staff_user: User,
    request_id: uuid.UUID,
    raw_code: str,
    *,
    verified_blood_group: str | None = None,
    ip_hash: str = "",
) -> tuple[Donation, DonorPledge, BloodRequest]:
    """Consume a one-time check-in PIN/QR, log an immutable Donation, and update donor cooldown."""
    now = datetime.now(tz=UTC)
    pin = _extract_pin_for_request(raw_code, request_id=request_id)

    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update(of=("self",))
            .select_related("hospital", "city")
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")
        if req.status not in (RequestStatus.ACTIVE, RequestStatus.PAUSED_TARGET_MET):
            raise RequestStateError(
                "Check-in is only allowed on active or paused requests.",
                code="request_not_open",
            )

        code_hash = hash_checkin_code(pin, request_id=str(req.id))
        pledge = (
            DonorPledge.objects.select_for_update()
            .filter(
                request=req,
                checkin_code_hash=code_hash,
                status__in=ACTIVE_PLEDGE_STATUSES,
            )
            .first()
        )
        if pledge is None:
            raise PledgeConflictError(
                "Invalid or already-used check-in code.",
                code="invalid_checkin_code",
            )
        if pledge.checkin_expires_at is not None and pledge.checkin_expires_at <= now:
            raise PledgeConflictError(
                "Check-in code has expired.",
                code="checkin_code_expired",
            )

        today = local_today(req.city)
        profile: DonorProfile | None = None
        if pledge.donor_id is not None:
            profile = (
                DonorProfile.objects.select_for_update(of=("self",))
                .select_related("city")
                .filter(user_id=pledge.donor_id)
                .first()
            )

        if verified_blood_group:
            effective_group = verified_blood_group
        elif profile is not None and profile.blood_group != BloodGroup.UNKNOWN:
            effective_group = profile.blood_group
        else:
            effective_group = req.blood_group_needed

        pledge.status = PledgeStatus.DONATED
        pledge.checked_in_by_staff = staff_user
        pledge.completed_at = now
        pledge.checkin_code_hash = ""
        pledge.save(
            update_fields=[
                "status",
                "checked_in_by_staff",
                "completed_at",
                "checkin_code_hash",
                "updated_at",
            ]
        )

        donation = Donation.objects.create(
            donor_id=pledge.donor_id,
            hospital_id=req.hospital_id,
            request=req,
            pledge=pledge,
            blood_group_at_donation=effective_group,
            donated_at=today,
            verified_by_staff=staff_user,
        )

        if profile is not None:
            profile.last_donation_at = today
            profile_fields = ["last_donation_at", "next_eligible_at", "updated_at"]
            if verified_blood_group:
                profile.blood_group = verified_blood_group
                profile.blood_group_status = BloodGroupStatus.HOSPITAL_VERIFIED
                profile_fields.extend(["blood_group", "blood_group_status"])
            profile.next_eligible_at = compute_next_eligible_at(
                last_donation_at=profile.last_donation_at,
                eligible_after=profile.eligible_after,
                sex_for_cooldown=profile.sex_for_cooldown,
                custom_cooldown_days=profile.custom_cooldown_days,
                city=profile.city,
            )
            profile.save(update_fields=profile_fields)

        req.active_pledge_count = max(0, req.active_pledge_count - 1)
        req.completed_donation_count += 1
        req.save(
            update_fields=[
                "active_pledge_count",
                "completed_donation_count",
                "updated_at",
            ]
        )

        record_audit_event(
            action="hospital.donation.completed",
            actor=staff_user,
            target_type="donation",
            target_id=str(donation.id),
            metadata={
                "blood_group": effective_group,
                "verified_blood_group": bool(verified_blood_group),
                "pledge_count": req.active_pledge_count,
            },
            ip_hash=ip_hash,
        )
    return donation, pledge, req


def defer_pledge_at_site(
    staff_user: User,
    request_id: uuid.UUID,
    pledge_id: uuid.UUID,
    *,
    eligible_after: date | None = None,
    ip_hash: str = "",
) -> tuple[DonorPledge, BloodRequest]:
    """Defer a pledged donor at site using only a generic eligible_after date (no reason text)."""
    now = datetime.now(tz=UTC)
    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update(of=("self",))
            .select_related("city")
            .filter(id=request_id, hospital_id=staff_user.hospital_id)
            .first()
        )
        if req is None:
            raise NotFound("Blood request not found.")

        pledge = DonorPledge.objects.select_for_update().filter(id=pledge_id, request=req).first()
        if pledge is None:
            raise NotFound("Pledge not found.")
        if pledge.status not in ACTIVE_PLEDGE_STATUSES:
            raise PledgeConflictError(
                "Only active pledges can be deferred at site.",
                code="pledge_not_deferrable",
            )

        if eligible_after is not None and eligible_after < local_today(req.city):
            raise ValidationError({"eligible_after": "Deferral date cannot be in the past."})

        pledge.status = PledgeStatus.DEFERRED_AT_SITE
        pledge.checked_in_by_staff = staff_user
        pledge.checkin_code_hash = ""
        pledge.save(
            update_fields=["status", "checked_in_by_staff", "checkin_code_hash", "updated_at"]
        )

        if pledge.donor_id is not None and eligible_after is not None:
            profile = (
                DonorProfile.objects.select_for_update(of=("self",))
                .select_related("city")
                .filter(user_id=pledge.donor_id)
                .first()
            )
            if profile is not None:
                if profile.eligible_after is None or eligible_after > profile.eligible_after:
                    profile.eligible_after = eligible_after
                profile.next_eligible_at = compute_next_eligible_at(
                    last_donation_at=profile.last_donation_at,
                    eligible_after=profile.eligible_after,
                    sex_for_cooldown=profile.sex_for_cooldown,
                    custom_cooldown_days=profile.custom_cooldown_days,
                    city=profile.city,
                )
                profile.save(update_fields=["eligible_after", "next_eligible_at", "updated_at"])

        req.active_pledge_count = max(0, req.active_pledge_count - 1)
        update_fields = ["active_pledge_count", "updated_at"]
        reopened = False
        if (
            req.status == RequestStatus.PAUSED_TARGET_MET
            and req.expires_at > now
            and req.active_pledge_count < req.target_pledge_count
        ):
            req.status = RequestStatus.ACTIVE
            req.next_wave_at = now
            update_fields.extend(["status", "next_wave_at"])
            reopened = True
        req.save(update_fields=update_fields)

        record_audit_event(
            action="hospital.pledge.deferred",
            actor=staff_user,
            target_type="donor_pledge",
            target_id=str(pledge.id),
            metadata={
                "status": req.status,
                "pledge_count": req.active_pledge_count,
            },
            ip_hash=ip_hash,
        )
        if reopened:
            rid = req.id
            transaction.on_commit(
                lambda request_id=rid: request_activated.send(
                    sender=BloodRequest,
                    request_id=request_id,
                    reason="pledge_deferred",
                )
            )
    return pledge, req
