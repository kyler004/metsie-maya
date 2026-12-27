"""Integration tests for family tickets, hospital request lifecycle, pledges, and check-in."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.contrib.gis.geos import Point
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import mint_access_token
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.crypto import hash_checkin_code, hash_token_sha256
from apps.core.models import AuditLog, IdempotencyRecord
from apps.donors.models import BloodGroup, BloodGroupStatus, DonorProfile, SexForCooldown
from apps.notifications.sms import get_in_memory_sms_outbox
from apps.requests.models import (
    BloodRequest,
    Donation,
    DonorPledge,
    PledgeStatus,
    RequestStatus,
)
from apps.requests.signals import request_activated, request_closed

pytestmark = pytest.mark.django_db


def _extract_otp(body: str) -> str:
    match = re.search(r"\b(\d{6})\b", body)
    assert match is not None, f"OTP not found in SMS body: {body!r}"
    return match.group(1)


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
    return client


def _make_world():
    city = City.objects.create(
        slug="yaounde-req-test",
        name_fr="Yaoundé",
        name_en="Yaounde",
        timezone="Africa/Douala",
        center_point=Point(11.5021, 3.848, srid=4326),
        default_pledge_multiplier=2,
        cooldown_male_days=90,
        cooldown_female_days=120,
        cooldown_unspecified_days=120,
        is_active=True,
    )
    hosp_a = Hospital.objects.create(
        city=city,
        name="Hôpital Central Synthétique",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Avenue Kennedy, Yaoundé",
        public_phone="+237222000111",
        location=Point(11.5117, 3.8689, srid=4326),
    )
    hosp_b = Hospital.objects.create(
        city=city,
        name="Hôpital Général Synthétique",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Ngousso, Yaoundé",
        public_phone="+237222000222",
        location=Point(11.5405, 3.8992, srid=4326),
    )
    hosp_pending = Hospital.objects.create(
        city=city,
        name="Clinique En Attente Synthétique",
        facility_type=FacilityType.CLINIC,
        status=HospitalStatus.PENDING,
        address_text="Bastos, Yaoundé",
        location=Point(11.513, 3.888, srid=4326),
    )
    staff_a = User.objects.create_staff_user(
        email="staff.a@central.cm",
        password="VeryStrongPassword!123",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hosp_a.id,
        display_name="Dr. A",
    )
    staff_b = User.objects.create_staff_user(
        email="staff.b@general.cm",
        password="VeryStrongPassword!123",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hosp_b.id,
        display_name="Dr. B",
    )
    staff_pending = User.objects.create_staff_user(
        email="staff.p@pending.cm",
        password="VeryStrongPassword!123",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hosp_pending.id,
        display_name="Dr. P",
    )
    return city, hosp_a, hosp_b, hosp_pending, staff_a, staff_b, staff_pending


def _make_donor(
    city: City,
    *,
    phone: str,
    alias: str,
    blood_group: str = BloodGroup.O_POS,
    sex: str = SexForCooldown.MALE,
    lat: float = 3.870,
    lng: float = 11.512,
) -> User:
    donor = User.objects.create_donor(phone=phone, display_name=alias)
    DonorProfile.objects.create(
        user=donor,
        city=city,
        blood_group=blood_group,
        blood_group_status=BloodGroupStatus.SELF_DECLARED,
        sex_for_cooldown=sex,
        is_available=True,
        location_home=Point(lng, lat, srid=4326),
        location_updated_at=datetime.now(tz=UTC),
        consent_version="v1",
        consented_at=datetime.now(tz=UTC),
    )
    return donor


def _submit_family_ticket_via_api(
    hospital: Hospital,
    *,
    phone: str = "+237670111222",
    blood_group: str = "O+",
    units_needed: int = 1,
    urgency: str = "CRITICAL",
    idem_key: str | None = None,
):
    outbox = get_in_memory_sms_outbox()
    outbox.clear()
    client = APIClient()

    r_otp = client.post(
        "/api/v1/family/tickets/otp/request/",
        {"phone": phone, "locale": "fr"},
        format="json",
    )
    assert r_otp.status_code == 200
    otp_code = _extract_otp(outbox.messages[-1]["body"])

    # Wrong OTP commits failed attempt and returns 401.
    r_bad = client.post(
        "/api/v1/family/tickets/otp/verify/",
        {
            "challenge_id": r_otp.data["challenge_id"],
            "phone": phone,
            "code": "000000" if otp_code != "000000" else "999999",
        },
        format="json",
    )
    assert r_bad.status_code == 401

    r_ver = client.post(
        "/api/v1/family/tickets/otp/verify/",
        {
            "challenge_id": r_otp.data["challenge_id"],
            "phone": phone,
            "code": otp_code,
        },
        format="json",
    )
    assert r_ver.status_code == 200
    submit_token = r_ver.data["family_submit_token"]

    payload = {
        "family_submit_token": submit_token,
        "phone": phone,
        "hospital_id": str(hospital.id),
        "blood_group_needed": blood_group,
        "units_needed": units_needed,
        "urgency": urgency,
        "ward_bed_ref": "Urgences Lit 3",
        "notes_public": "Besoin urgent de sang compatible.",
    }
    headers = {"HTTP_IDEMPOTENCY_KEY": idem_key} if idem_key else {}
    r_create = client.post("/api/v1/family/tickets/", payload, format="json", **headers)
    return r_create, payload, headers


def test_family_ticket_otp_idempotency_tracking_and_zero_pii(django_capture_on_commit_callbacks):
    _city, hosp_a, _hosp_b, hosp_pending, staff_a, staff_b, staff_pending = _make_world()

    # Pending hospital cannot accept family tickets.
    r_pend, _, _ = _submit_family_ticket_via_api(hosp_pending, phone="+237670999888")
    assert r_pend.status_code == 400

    # Valid submission with Idempotency-Key returns same ticket & tracking token on retry.
    r_create, payload, headers = _submit_family_ticket_via_api(
        hosp_a,
        phone="+237670111222",
        units_needed=2,
        urgency="CRITICAL",
        idem_key="fam-idem-1",
    )
    assert r_create.status_code == 201
    ticket_id = r_create.data["id"]
    tracking_token = r_create.data["tracking_token"]
    assert r_create.data["status"] == RequestStatus.PENDING_HOSPITAL_APPROVAL
    assert r_create.data["target_pledge_count"] == 4
    assert r_create.data["tracking_path"] == f"/track/{tracking_token}"

    # Verify DB stores only SHA-256 hash of tracking token & encrypted phone.
    db_req = BloodRequest.objects.get(id=ticket_id)
    assert db_req.tracking_token_hash == hash_token_sha256(tracking_token)
    assert "+237670111222" not in (db_req.family_phone_enc or "")
    assert IdempotencyRecord.objects.count() == 1

    # Idempotent replay returns exact same response body without creating a duplicate row.
    r_replay = APIClient().post("/api/v1/family/tickets/", payload, format="json", **headers)
    assert r_replay.status_code == 201
    assert r_replay.data["id"] == ticket_id
    assert r_replay.data["tracking_token"] == tracking_token
    assert BloodRequest.objects.count() == 1

    # Reusing same Idempotency-Key with a different payload returns 409.
    mutated = {**payload, "units_needed": 3}
    r_conflict = APIClient().post("/api/v1/family/tickets/", mutated, format="json", **headers)
    assert r_conflict.status_code == 409

    # Phone mismatch against submit JWT returns 401.
    wrong_phone = {**payload, "phone": "+237699000111"}
    r_mismatch = APIClient().post("/api/v1/family/tickets/", wrong_phone, format="json")
    assert r_mismatch.status_code == 401

    # Opaque tracking endpoint exposes status only (zero PII / internal hashes).
    r_track = APIClient().get(f"/api/v1/family/tickets/track/{tracking_token}/")
    assert r_track.status_code == 200
    assert r_track.data["status"] == RequestStatus.PENDING_HOSPITAL_APPROVAL
    track_blob = str(r_track.data)
    assert "670111222" not in track_blob
    assert "family_phone" not in track_blob
    assert "tracking_token_hash" not in track_blob
    assert (
        APIClient().get("/api/v1/family/tickets/track/nonexistent-token-123456/").status_code == 404
    )

    # Unverified hospital staff receives 403.
    assert _auth_client(staff_pending).get("/api/v1/hospital/queue/").status_code == 403

    # Cross-hospital isolation: staff_b cannot see or approve staff_a's ticket (404).
    assert _auth_client(staff_b).get("/api/v1/hospital/queue/").data["results"] == []
    assert (
        _auth_client(staff_b)
        .post(f"/api/v1/hospital/queue/{ticket_id}/approve/", {}, format="json")
        .status_code
        == 404
    )
    assert _auth_client(staff_b).get(f"/api/v1/hospital/requests/{ticket_id}/").status_code == 404

    # Staff A approves with desk override (units 2 -> 1, urgency CRITICAL) and fires signal.
    activated_events: list[tuple[str, str]] = []

    def _on_activated(sender, request_id, reason, **kwargs):
        activated_events.append((str(request_id), reason))

    request_activated.connect(_on_activated)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            r_app = _auth_client(staff_a).post(
                f"/api/v1/hospital/queue/{ticket_id}/approve/",
                {"units_needed": 1, "blood_group_needed": "A+", "require_isogroup_only": True},
                format="json",
            )
    finally:
        request_activated.disconnect(_on_activated)

    assert r_app.status_code == 200
    assert r_app.data["status"] == RequestStatus.ACTIVE
    assert r_app.data["blood_group_needed"] == "A+"
    assert r_app.data["units_needed"] == 1
    assert r_app.data["target_pledge_count"] == 2
    assert r_app.data["require_isogroup_only"] is True
    assert activated_events == [(ticket_id, "family_approved")]

    # Re-approving or rejecting an ACTIVE ticket returns 409.
    assert (
        _auth_client(staff_a)
        .post(f"/api/v1/hospital/queue/{ticket_id}/approve/", {}, format="json")
        .status_code
        == 409
    )
    assert (
        _auth_client(staff_a)
        .post(
            f"/api/v1/hospital/queue/{ticket_id}/reject/",
            {"reason": "Duplicate"},
            format="json",
        )
        .status_code
        == 409
    )

    # Audit logs must contain zero phone numbers or tracking tokens.
    for entry in AuditLog.objects.all():
        blob = str(entry.metadata_json)
        assert "670111222" not in blob
        assert tracking_token not in blob


def test_hospital_reject_extend_fulfill_close_and_signals(django_capture_on_commit_callbacks):
    _city, hosp_a, _hosp_b, _hp, staff_a, _sb, _sp = _make_world()
    r_fam, _, _ = _submit_family_ticket_via_api(hosp_a, phone="+237671222333")
    fam_id = r_fam.data["id"]

    closed_events: list[tuple[str, str]] = []

    def _on_closed(sender, request_id, status, **kwargs):
        closed_events.append((str(request_id), status))

    request_closed.connect(_on_closed)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            r_rej = _auth_client(staff_a).post(
                f"/api/v1/hospital/queue/{fam_id}/reject/",
                {"reason": "Patient already transfused"},
                format="json",
            )
            assert r_rej.status_code == 200
            assert r_rej.data["status"] == RequestStatus.REJECTED

            # Direct hospital request creation with idempotency.
            r_dir = _auth_client(staff_a).post(
                "/api/v1/hospital/requests/",
                {
                    "blood_group_needed": "O-",
                    "units_needed": 1,
                    "urgency": "CRITICAL",
                    "ward_bed_ref": "Maternité",
                },
                format="json",
                HTTP_IDEMPOTENCY_KEY="hosp-req-1",
            )
            assert r_dir.status_code == 201
            req_id = r_dir.data["id"]
            r_dir_dup = _auth_client(staff_a).post(
                "/api/v1/hospital/requests/",
                {
                    "blood_group_needed": "O-",
                    "units_needed": 1,
                    "urgency": "CRITICAL",
                    "ward_bed_ref": "Maternité",
                },
                format="json",
                HTTP_IDEMPOTENCY_KEY="hosp-req-1",
            )
            assert r_dir_dup.status_code == 201
            assert r_dir_dup.data["id"] == req_id

            # Extend is capped at now + 72h.
            r_ext = _auth_client(staff_a).post(
                f"/api/v1/hospital/requests/{req_id}/extend/",
                {"extend_hours": 72},
                format="json",
            )
            assert r_ext.status_code == 200
            new_exp = datetime.fromisoformat(r_ext.data["expires_at"].replace("Z", "+00:00"))
            assert new_exp <= datetime.now(tz=UTC) + timedelta(hours=72, minutes=1)

            # Fulfill emits request_closed and blocks re-closing (409).
            r_ful = _auth_client(staff_a).post(f"/api/v1/hospital/requests/{req_id}/fulfill/")
            assert r_ful.status_code == 200
            assert r_ful.data["status"] == RequestStatus.FULFILLED
            assert (
                _auth_client(staff_a).post(f"/api/v1/hospital/requests/{req_id}/close/").status_code
                == 409
            )
    finally:
        request_closed.disconnect(_on_closed)

    assert (fam_id, RequestStatus.REJECTED) in closed_events
    assert (req_id, RequestStatus.FULFILLED) in closed_events


def test_pledge_buffer_auto_pause_reopen_checkin_and_deferral(django_capture_on_commit_callbacks):
    city, hosp_a, _hosp_b, _hp, staff_a, _sb, _sp = _make_world()
    donor_1 = _make_donor(city, phone="+237672000001", alias="Alice", blood_group=BloodGroup.O_POS)
    donor_2 = _make_donor(city, phone="+237672000002", alias="Bob", blood_group=BloodGroup.O_POS)
    donor_3 = _make_donor(city, phone="+237672000003", alias="Chloé", blood_group=BloodGroup.O_POS)

    # Create direct hospital request: 1 unit => target_pledge_count = 2.
    r_req = _auth_client(staff_a).post(
        "/api/v1/hospital/requests/",
        {"blood_group_needed": "O+", "units_needed": 1, "urgency": "URGENT"},
        format="json",
    )
    assert r_req.status_code == 201
    req_id = r_req.data["id"]

    # Self-check required.
    assert (
        _auth_client(donor_1)
        .post(
            f"/api/v1/donor/requests/{req_id}/pledge/",
            {"self_check_confirmed": False},
            format="json",
        )
        .status_code
        == 400
    )

    # Donor 1 pledges -> active_pledge_count = 1, still ACTIVE.
    r_p1 = _auth_client(donor_1).post(
        f"/api/v1/donor/requests/{req_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert r_p1.status_code == 201
    p1_id = r_p1.data["id"]
    p1_code = r_p1.data["checkin_code"]
    p1_qr = r_p1.data["qr_payload"]
    assert p1_qr == f"MM1:{req_id}:{p1_code}"
    assert r_p1.data["distance_band"] == "< 2 km"
    assert r_p1.data["request_status"] == RequestStatus.ACTIVE
    assert DonorPledge.objects.get(id=p1_id).checkin_code_hash == hash_checkin_code(
        p1_code, request_id=req_id
    )

    # Duplicate pledge by Donor 1 returns 409.
    assert (
        _auth_client(donor_1)
        .post(
            f"/api/v1/donor/requests/{req_id}/pledge/",
            {"self_check_confirmed": True},
            format="json",
        )
        .status_code
        == 409
    )

    # Donor 2 pledges -> target met (2/2), auto-pauses to PAUSED_TARGET_MET.
    r_p2 = _auth_client(donor_2).post(
        f"/api/v1/donor/requests/{req_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert r_p2.status_code == 201
    p2_id = r_p2.data["id"]
    assert r_p2.data["request_status"] == RequestStatus.PAUSED_TARGET_MET

    # Third donor cannot pledge while PAUSED_TARGET_MET.
    assert (
        _auth_client(donor_3)
        .post(
            f"/api/v1/donor/requests/{req_id}/pledge/",
            {"self_check_confirmed": True},
            format="json",
        )
        .status_code
        == 409
    )

    # Donor 2 cancels -> auto-reopens to ACTIVE and fires request_activated.
    reopened: list[str] = []

    def _on_reopen(sender, request_id, reason, **kwargs):
        reopened.append(f"{request_id}:{reason}")

    request_activated.connect(_on_reopen)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            r_cancel = _auth_client(donor_2).post(f"/api/v1/donor/pledges/{p2_id}/cancel/")
            assert r_cancel.status_code == 200
            assert r_cancel.data["status"] == PledgeStatus.CANCELLED
            assert r_cancel.data["request_status"] == RequestStatus.ACTIVE
    finally:
        request_activated.disconnect(_on_reopen)
    assert reopened == [f"{req_id}:pledge_cancelled"]

    # Donor 3 pledges -> pauses again (2/2). Hospital defers Donor 3 at site -> reopens!
    r_p3 = _auth_client(donor_3).post(
        f"/api/v1/donor/requests/{req_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert r_p3.status_code == 201
    p3_id = r_p3.data["id"]
    future_date = (date.today() + timedelta(days=30)).isoformat()
    r_defer = _auth_client(staff_a).post(
        f"/api/v1/hospital/requests/{req_id}/defer-pledge/",
        {"pledge_id": p3_id, "eligible_after": future_date},
        format="json",
    )
    assert r_defer.status_code == 200
    assert r_defer.data["pledge_status"] == PledgeStatus.DEFERRED_AT_SITE
    assert r_defer.data["request_status"] == RequestStatus.ACTIVE
    assert r_defer.data["active_pledge_count"] == 1
    assert DonorProfile.objects.get(user=donor_3).eligible_after == date.fromisoformat(future_date)

    # Hospital detail view shows anonymized pledge summaries (zero phone/email/coords/hashes).
    r_detail = _auth_client(staff_a).get(f"/api/v1/hospital/requests/{req_id}/")
    assert r_detail.status_code == 200
    detail_blob = str(r_detail.data)
    assert "672000001" not in detail_blob
    assert "location_home" not in detail_blob
    assert "checkin_code_hash" not in detail_blob
    assert "Alice" in detail_blob

    # Hospital checks in Donor 1 via QR payload with Idempotency-Key and verified blood group.
    r_chk = _auth_client(staff_a).post(
        f"/api/v1/hospital/requests/{req_id}/checkin/",
        {"code": p1_qr, "verified_blood_group": "O-"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="chk-p1",
    )
    assert r_chk.status_code == 200
    assert r_chk.data["blood_group_at_donation"] == "O-"
    assert r_chk.data["completed_donation_count"] == 1
    assert r_chk.data["active_pledge_count"] == 0

    # Idempotent replay returns same donation result.
    r_chk_replay = _auth_client(staff_a).post(
        f"/api/v1/hospital/requests/{req_id}/checkin/",
        {"code": p1_qr, "verified_blood_group": "O-"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="chk-p1",
    )
    assert r_chk_replay.status_code == 200
    assert r_chk_replay.data["donation_id"] == r_chk.data["donation_id"]

    # Reusing the same PIN without the same idempotency key fails (409 one-time use).
    assert (
        _auth_client(staff_a)
        .post(
            f"/api/v1/hospital/requests/{req_id}/checkin/",
            {"code": p1_code},
            format="json",
        )
        .status_code
        == 409
    )

    # Donor 1 profile updated with HOSPITAL_VERIFIED badge and cooldown date.
    prof1 = DonorProfile.objects.get(user=donor_1)
    assert prof1.blood_group == "O-"
    assert prof1.blood_group_status == BloodGroupStatus.HOSPITAL_VERIFIED
    assert prof1.last_donation_at is not None
    assert prof1.next_eligible_at is not None
    assert prof1.next_eligible_at >= prof1.last_donation_at + timedelta(days=90)

    # Donor in cooldown cannot pledge on a new request.
    r_req2 = _auth_client(staff_a).post(
        "/api/v1/hospital/requests/",
        {"blood_group_needed": "O-", "units_needed": 1, "urgency": "CRITICAL"},
        format="json",
    )
    assert (
        _auth_client(donor_1)
        .post(
            f"/api/v1/donor/requests/{r_req2.data['id']}/pledge/",
            {"self_check_confirmed": True},
            format="json",
        )
        .status_code
        == 409
    )

    # Summary endpoint uses denormalized counters.
    r_sum = _auth_client(staff_a).get("/api/v1/hospital/summary/")
    assert r_sum.status_code == 200
    assert r_sum.data["active_requests_count"] == 2
    assert r_sum.data["total_completed_donations"] == 1

    # Donor export includes pledges & donations (no secret hashes).
    r_exp = _auth_client(donor_1).get("/api/v1/donor/export/")
    assert r_exp.status_code == 200
    assert len(r_exp.data["pledges"]) == 1
    assert len(r_exp.data["donations"]) == 1
    assert "checkin_code_hash" not in str(r_exp.data)

    # Donor donations cursor endpoint works cleanly.
    r_dons = _auth_client(donor_1).get("/api/v1/donor/donations/")
    assert r_dons.status_code == 200
    assert len(r_dons.data["results"]) == 1


def test_donor_erasure_cancels_active_pledge_reopens_request_and_anonymizes_donation():
    city, _hosp_a, _hosp_b, _hp, staff_a, _sb, _sp = _make_world()
    donor_1 = _make_donor(city, phone="+237673000001", alias="Eva", blood_group=BloodGroup.A_POS)
    donor_2 = _make_donor(city, phone="+237673000002", alias="Frank", blood_group=BloodGroup.A_POS)

    # Request target = 2.
    r_req = _auth_client(staff_a).post(
        "/api/v1/hospital/requests/",
        {"blood_group_needed": "A+", "units_needed": 1, "urgency": "URGENT"},
        format="json",
    )
    req_id = r_req.data["id"]

    # Donor 1 completes a donation first (so Donation row exists), Donor 2 & 3 fill buffer on req2.
    r_p1 = _auth_client(donor_1).post(
        f"/api/v1/donor/requests/{req_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert r_p1.status_code == 201
    r_chk = _auth_client(staff_a).post(
        f"/api/v1/hospital/requests/{req_id}/checkin/",
        {"code": r_p1.data["checkin_code"]},
        format="json",
    )
    assert r_chk.status_code == 200
    donation_id = r_chk.data["donation_id"]

    # Erase donor_1 -> donation stays for hospital counts, donor FK becomes NULL,
    # and the historical pledge alias is wiped.
    assert _auth_client(donor_1).delete("/api/v1/donor/me/").status_code == 204
    don = Donation.objects.get(id=donation_id)
    assert don.donor_id is None
    hist_pledge = DonorPledge.objects.get(id=r_p1.data["id"])
    assert hist_pledge.donor_id is None
    assert hist_pledge.donor_alias == ""

    # Second request paused by donor_2 + donor_3; erasing donor_2 cancels pledge and reopens!
    donor_3 = _make_donor(city, phone="+237673000003", alias="Grace", blood_group=BloodGroup.A_POS)
    r_req2 = _auth_client(staff_a).post(
        "/api/v1/hospital/requests/",
        {"blood_group_needed": "A+", "units_needed": 1, "urgency": "URGENT"},
        format="json",
    )
    req2_id = r_req2.data["id"]
    p2 = _auth_client(donor_2).post(
        f"/api/v1/donor/requests/{req2_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    p3 = _auth_client(donor_3).post(
        f"/api/v1/donor/requests/{req2_id}/pledge/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert p3.data["request_status"] == RequestStatus.PAUSED_TARGET_MET

    assert _auth_client(donor_2).delete("/api/v1/donor/me/").status_code == 204
    req2 = BloodRequest.objects.get(id=req2_id)
    assert req2.status == RequestStatus.ACTIVE
    assert req2.active_pledge_count == 1
    p2_db = DonorPledge.objects.get(id=p2.data["id"])
    assert p2_db.status == PledgeStatus.CANCELLED
    assert p2_db.donor_id is None
    assert p2_db.donor_alias == ""
    assert p2_db.checkin_code_hash == ""


def test_explain_uses_requests_and_pledge_indexes():
    city, hosp_a, _hosp_b, _hp, _sa, _sb, _sp = _make_world()
    now = datetime.now(tz=UTC)
    BloodRequest.objects.bulk_create(
        [
            BloodRequest(
                city=city,
                hospital=hosp_a,
                source="HOSPITAL",
                status=RequestStatus.ACTIVE if i % 2 == 0 else RequestStatus.FULFILLED,
                urgency="URGENT",
                blood_group_needed="O+",
                units_needed=1,
                target_pledge_count=2,
                expires_at=now + timedelta(hours=24),
            )
            for i in range(200)
        ]
    )
    target = BloodRequest.objects.filter(hospital=hosp_a, status=RequestStatus.ACTIVE).first()
    assert target is not None
    DonorPledge.objects.bulk_create(
        [
            DonorPledge(
                request=target,
                donor=None,
                donor_alias=f"D{i}",
                status=PledgeStatus.PLEDGED,
                checkin_code_hash=f"{i:064x}",
                self_check_confirmed_at=now,
            )
            for i in range(50)
        ]
    )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE blood_requests;")
        cursor.execute("ANALYZE donor_pledges;")
        cursor.execute("SET LOCAL enable_seqscan = off;")
        cursor.execute(
            """
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT id FROM blood_requests
            WHERE hospital_id = %s AND status = 'ACTIVE'
            ORDER BY created_at DESC
            LIMIT 25;
            """,
            [str(hosp_a.id)],
        )
        plan_req = "\n".join(r[0] for r in cursor.fetchall())
        cursor.execute(
            """
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT id FROM donor_pledges
            WHERE request_id = %s AND checkin_code_hash = %s
            LIMIT 1;
            """,
            [str(target.id), f"{25:064x}"],
        )
        plan_pledge = "\n".join(r[0] for r in cursor.fetchall())

    assert "idx_req_hosp_status_created" in plan_req
    assert "idx_pledge_req_checkin_hash" in plan_pledge
