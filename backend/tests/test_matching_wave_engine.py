"""Tests for ABO/Rh matrix, PostGIS UNION ALL wave engine, Procrastinate tasks, and alerts."""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.gis.geos import Point
from django.db import connection
from procrastinate.contrib.django.models import ProcrastinateJob
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import mint_access_token
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.models import AuditLog
from apps.donors.eligibility import local_today
from apps.donors.models import BloodGroup, BloodGroupStatus, DonorProfile
from apps.matching.compatibility import (
    COMPATIBLE_DONOR_GROUPS,
    candidate_cap_for_wave,
    eligible_blood_groups,
    wave_plan_for_city,
)
from apps.matching.models import (
    AlertChannel,
    AlertResponse,
    AlertWave,
    DonationAlert,
    MatchMode,
    WaveStatus,
)
from apps.matching.queries import CANDIDATE_QUERY_SQL, build_candidate_query_params
from apps.matching.services import (
    dispatch_cancellation_alerts,
    execute_alert_wave,
    run_matching_maintenance,
)
from apps.matching.signals import request_cancellations_ready, wave_alerts_created
from apps.matching.tasks import enqueue_wave_job
from apps.requests.models import (
    BloodRequest,
    DonorPledge,
    PledgeStatus,
    RequestSource,
    RequestStatus,
    RequestUrgency,
)
from apps.requests.signals import request_activated

pytestmark = pytest.mark.django_db

# Yaoundé Central synthetic coordinates (lat, lng).
HOSP_LAT = 3.8689
HOSP_LNG = 11.5117


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
    return client


def _make_city_and_hospital():
    city = City.objects.create(
        slug="yaounde-wave-test",
        name_fr="Yaoundé",
        name_en="Yaounde",
        timezone="Africa/Douala",
        center_point=Point(HOSP_LNG, HOSP_LAT, srid=4326),
        wave_radii_km=[5, 15, 30],
        wave_interval_minutes=12,
        default_pledge_multiplier=2,
        daily_alert_cap=2,
        is_active=True,
    )
    hospital = Hospital.objects.create(
        city=city,
        name="Hôpital Central Wave Test",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Avenue Kennedy, Yaoundé",
        location=Point(HOSP_LNG, HOSP_LAT, srid=4326),
    )
    staff = User.objects.create_staff_user(
        email="wave.staff@central.cm",
        password="VeryStrongPassword!123",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hospital.id,
        display_name="Dr. Wave",
    )
    return city, hospital, staff


def _make_donor(
    city: City,
    *,
    phone: str,
    alias: str,
    blood_group: str = BloodGroup.O_POS,
    home: tuple[float, float] | None = (HOSP_LAT + 0.009, HOSP_LNG + 0.009),
    work: tuple[float, float] | None = None,
    is_available: bool = True,
    consented: bool = True,
    next_eligible_at=None,
    daily_alert_count: int = 0,
    daily_alert_window_date=None,
    push_opt_in: bool = False,
    sms_opt_in: bool = True,
) -> User:
    user = User.objects.create_donor(phone=phone, display_name=alias)
    now = datetime.now(tz=UTC)
    DonorProfile.objects.create(
        user=user,
        city=city,
        blood_group=blood_group,
        blood_group_status=BloodGroupStatus.SELF_DECLARED,
        is_available=is_available,
        location_home=Point(home[1], home[0], srid=4326) if home else None,
        location_work=Point(work[1], work[0], srid=4326) if work else None,
        location_updated_at=now if (home or work) else None,
        next_eligible_at=next_eligible_at,
        daily_alert_count=daily_alert_count,
        daily_alert_window_date=daily_alert_window_date,
        push_opt_in=push_opt_in,
        sms_opt_in=sms_opt_in,
        consent_version="v1" if consented else "",
        consented_at=now if consented else None,
    )
    return user


def _make_request(
    city: City,
    hospital: Hospital,
    *,
    blood_group: str = "O+",
    units_needed: int = 1,
    require_isogroup_only: bool = False,
    status: str = RequestStatus.ACTIVE,
    expires_in_hours: int = 24,
) -> BloodRequest:
    now = datetime.now(tz=UTC)
    return BloodRequest.objects.create(
        city=city,
        hospital=hospital,
        source=RequestSource.HOSPITAL,
        status=status,
        urgency=RequestUrgency.URGENT,
        blood_group_needed=blood_group,
        units_needed=units_needed,
        target_pledge_count=units_needed * city.default_pledge_multiplier,
        require_isogroup_only=require_isogroup_only,
        next_wave_at=now if status == RequestStatus.ACTIVE else None,
        expires_at=now + timedelta(hours=expires_in_hours),
    )


def test_abo_rh_compatibility_matrix_and_wave_plan():
    expected = {
        "O-": ("O-",),
        "O+": ("O+", "O-"),
        "A-": ("A-", "O-"),
        "A+": ("A+", "A-", "O+", "O-"),
        "B-": ("B-", "O-"),
        "B+": ("B+", "B-", "O+", "O-"),
        "AB-": ("AB-", "A-", "B-", "O-"),
        "AB+": ("AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-"),
    }
    assert COMPATIBLE_DONOR_GROUPS == expected

    for group, compat in expected.items():
        assert eligible_blood_groups(group, match_mode=MatchMode.ISOGROUP) == (group,)
        assert eligible_blood_groups(group, match_mode=MatchMode.COMPATIBLE) == compat
        assert eligible_blood_groups(
            group,
            match_mode=MatchMode.COMPATIBLE,
            require_isogroup_only=True,
        ) == (group,)

    with pytest.raises(ValueError):
        eligible_blood_groups("UNKNOWN", match_mode=MatchMode.COMPATIBLE)

    city, _hosp, _staff = _make_city_and_hospital()
    assert wave_plan_for_city(city) == [
        (1, 5, MatchMode.ISOGROUP),
        (2, 15, MatchMode.COMPATIBLE),
        (3, 30, MatchMode.COMPATIBLE),
    ]
    assert wave_plan_for_city(city, require_isogroup_only=True) == [
        (1, 5, MatchMode.ISOGROUP),
        (2, 15, MatchMode.ISOGROUP),
        (3, 30, MatchMode.ISOGROUP),
    ]
    assert candidate_cap_for_wave(1, 1) == 50
    assert candidate_cap_for_wave(1, 2) == 100
    assert candidate_cap_for_wave(1, 10) == 200
    assert candidate_cap_for_wave(2, 10) == 400
    assert candidate_cap_for_wave(3, 10) == 500


def test_expanding_waves_home_work_exclusions_daily_cap_and_dedupe(
    django_capture_on_commit_callbacks,
):
    city, hospital, _staff = _make_city_and_hospital()
    today = local_today(city)
    yesterday = today - timedelta(days=1)

    # Wave 1 eligible: O+ near home (push opt-in) & O+ far home but near work (sms only).
    d_home = _make_donor(
        city,
        phone="+237675000001",
        alias="HomeNear",
        blood_group=BloodGroup.O_POS,
        home=(HOSP_LAT + 0.01, HOSP_LNG),  # ~1.1 km
        push_opt_in=True,
        sms_opt_in=True,
    )
    d_work = _make_donor(
        city,
        phone="+237675000002",
        alias="WorkNear",
        blood_group=BloodGroup.O_POS,
        home=(HOSP_LAT + 0.20, HOSP_LNG),  # ~22 km away
        work=(HOSP_LAT, HOSP_LNG + 0.02),  # ~2.2 km away
        push_opt_in=False,
        sms_opt_in=True,
    )
    # Wave 1 eligible via yesterday's alert cap rollover.
    d_rollover = _make_donor(
        city,
        phone="+237675000003",
        alias="Rollover",
        blood_group=BloodGroup.O_POS,
        home=(HOSP_LAT + 0.015, HOSP_LNG),
        daily_alert_count=2,
        daily_alert_window_date=yesterday,
        push_opt_in=False,
        sms_opt_in=False,
    )
    # Wave 2 eligible: O- compatible at ~10 km.
    d_compat_w2 = _make_donor(
        city,
        phone="+237675000004",
        alias="CompatW2",
        blood_group=BloodGroup.O_NEG,
        home=(HOSP_LAT + 0.09, HOSP_LNG),  # ~10 km
    )
    # Wave 3 eligible: O- compatible at ~22 km.
    d_compat_w3 = _make_donor(
        city,
        phone="+237675000005",
        alias="CompatW3",
        blood_group=BloodGroup.O_NEG,
        home=(HOSP_LAT + 0.20, HOSP_LNG),  # ~22 km
    )
    # Excluded donors.
    _make_donor(city, phone="+237675000010", alias="Unknown", blood_group=BloodGroup.UNKNOWN)
    _make_donor(city, phone="+237675000011", alias="Unavailable", is_available=False)
    _make_donor(city, phone="+237675000012", alias="NoConsent", consented=False)
    _make_donor(
        city,
        phone="+237675000013",
        alias="Cooldown",
        next_eligible_at=today + timedelta(days=30),
    )
    _make_donor(
        city,
        phone="+237675000014",
        alias="CapHit",
        daily_alert_count=2,
        daily_alert_window_date=today,
    )
    _make_donor(
        city,
        phone="+237675000015",
        alias="WrongGroup",
        blood_group=BloodGroup.A_POS,
    )
    _make_donor(
        city,
        phone="+237675000016",
        alias="TooFar",
        blood_group=BloodGroup.O_POS,
        home=(HOSP_LAT + 0.40, HOSP_LNG),  # ~44 km
    )

    req = _make_request(city, hospital, blood_group="O+", units_needed=2)
    wave_signals: list[tuple[str, int]] = []

    def _on_wave_alerts(sender, request_id, wave_id, alert_ids, **kwargs):
        wave_signals.append((str(request_id), len(alert_ids)))

    wave_alerts_created.connect(_on_wave_alerts)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            w1 = execute_alert_wave(req.id, wave_number=1)
    finally:
        wave_alerts_created.disconnect(_on_wave_alerts)

    assert w1 is not None and w1.status == WaveStatus.COMPLETED
    assert w1.radius_km == 5 and w1.match_mode == MatchMode.ISOGROUP
    assert w1.matched_count == 3 and w1.dispatched_count == 3
    assert wave_signals == [(str(req.id), 3)]

    w1_alerts = {a.donor_id: a for a in DonationAlert.objects.filter(request=req)}
    assert set(w1_alerts.keys()) == {d_home.id, d_work.id, d_rollover.id}
    assert w1_alerts[d_home.id].primary_channel == AlertChannel.PUSH
    assert w1_alerts[d_work.id].primary_channel == AlertChannel.SMS
    assert w1_alerts[d_work.id].distance_band == "< 5 km"
    assert w1_alerts[d_rollover.id].primary_channel == AlertChannel.IN_APP

    # Daily alert counter rolled over from yesterday's 2 -> today's 1.
    prof_rollover = DonorProfile.objects.get(user=d_rollover)
    assert prof_rollover.daily_alert_count == 1
    assert prof_rollover.daily_alert_window_date == today

    # Wave 2 scheduled via Procrastinate.
    assert ProcrastinateJob.objects.filter(
        queueing_lock=f"wave:{req.id}:2",
    ).exists()

    # Coalescing duplicate enqueue returns None without error.
    assert enqueue_wave_job(req.id, wave_number=2) is None

    # Idempotent re-execution of completed Wave 1 is a no-op.
    w1_again = execute_alert_wave(req.id, wave_number=1)
    assert w1_again is not None and w1_again.dispatched_count == 3
    assert DonationAlert.objects.filter(request=req).count() == 3

    # Wave 2 expands to 15 km COMPATIBLE and excludes already-alerted donors.
    with django_capture_on_commit_callbacks(execute=True):
        w2 = execute_alert_wave(req.id, wave_number=2)
    assert w2 is not None and w2.status == WaveStatus.COMPLETED
    assert w2.matched_count == 1 and w2.dispatched_count == 1
    assert DonationAlert.objects.filter(request=req, donor=d_compat_w2).exists()

    # Wave 3 expands to 30 km COMPATIBLE and matches d_compat_w3 only.
    w3 = execute_alert_wave(req.id, wave_number=3)
    assert w3 is not None and w3.status == WaveStatus.COMPLETED
    assert w3.matched_count == 1 and w3.dispatched_count == 1
    assert DonationAlert.objects.filter(request=req, donor=d_compat_w3).exists()

    req.refresh_from_db()
    assert req.current_wave_number == 3
    assert req.current_radius_km == 30
    assert req.alerts_sent_count == 5
    assert req.next_wave_at is None
    assert AuditLog.objects.filter(action="matching.wave.completed").count() == 3


def test_isogroup_only_override_excludes_compatible_groups():
    city, hospital, _staff = _make_city_and_hospital()
    d_exact = _make_donor(
        city,
        phone="+237676000001",
        alias="Exact",
        blood_group=BloodGroup.O_POS,
        home=(HOSP_LAT + 0.09, HOSP_LNG),  # ~10 km
    )
    d_universal = _make_donor(
        city,
        phone="+237676000002",
        alias="ONeg",
        blood_group=BloodGroup.O_NEG,
        home=(HOSP_LAT + 0.09, HOSP_LNG),
    )
    req = _make_request(city, hospital, blood_group="O+", require_isogroup_only=True)
    w2 = execute_alert_wave(req.id, wave_number=2)
    assert w2 is not None and w2.match_mode == MatchMode.ISOGROUP
    assert DonationAlert.objects.filter(request=req, donor=d_exact).exists()
    assert not DonationAlert.objects.filter(request=req, donor=d_universal).exists()


def test_donor_alert_inbox_accept_decline_export_erasure_and_cancellation(
    django_capture_on_commit_callbacks,
):
    city, hospital, staff = _make_city_and_hospital()
    d1 = _make_donor(city, phone="+237677000001", alias="Alice")
    d2 = _make_donor(city, phone="+237677000002", alias="Bob")
    d3 = _make_donor(city, phone="+237677000003", alias="Chloé")

    # Create direct hospital request (1 unit => target_pledge_count = 2) -> queues Wave 1.
    with django_capture_on_commit_callbacks(execute=True):
        r_req = _auth_client(staff).post(
            "/api/v1/hospital/requests/",
            {"blood_group_needed": "O+", "units_needed": 1, "urgency": "CRITICAL"},
            format="json",
        )
    assert r_req.status_code == 201
    req_id = uuid.UUID(r_req.data["id"])
    assert ProcrastinateJob.objects.filter(queueing_lock=f"wave:{req_id}:1").exists()

    execute_alert_wave(req_id, wave_number=1)
    a1 = DonationAlert.objects.get(request_id=req_id, donor=d1)
    a2 = DonationAlert.objects.get(request_id=req_id, donor=d2)
    a3 = DonationAlert.objects.get(request_id=req_id, donor=d3)

    # Donor 1 lists inbox with status filter.
    r_inbox = _auth_client(d1).get("/api/v1/donor/alerts/?status=PENDING")
    assert r_inbox.status_code == 200
    assert len(r_inbox.data["results"]) == 1
    assert r_inbox.data["results"][0]["id"] == str(a1.id)
    assert "location_home" not in str(r_inbox.data)

    # Donor 1 accepts -> creates pledge + returns one-time PIN/QR.
    r_acc1 = _auth_client(d1).post(
        f"/api/v1/donor/alerts/{a1.id}/accept/",
        {"self_check_confirmed": True},
        format="json",
    )
    assert r_acc1.status_code == 201
    assert r_acc1.data["qr_payload"].startswith(f"MM1:{req_id}:")
    a1.refresh_from_db()
    assert a1.response_status == AlertResponse.ACCEPTED
    # Double accept returns 409.
    assert (
        _auth_client(d1)
        .post(
            f"/api/v1/donor/alerts/{a1.id}/accept/",
            {"self_check_confirmed": True},
            format="json",
        )
        .status_code
        == 409
    )

    # Donor 2 declines -> 200, second decline -> 409.
    r_dec = _auth_client(d2).post(f"/api/v1/donor/alerts/{a2.id}/decline/", {}, format="json")
    assert r_dec.status_code == 200
    assert r_dec.data["response_status"] == AlertResponse.DECLINED
    assert (
        _auth_client(d2)
        .post(f"/api/v1/donor/alerts/{a2.id}/decline/", {}, format="json")
        .status_code
        == 409
    )

    # Export includes alert history for donor 1.
    r_exp = _auth_client(d1).get("/api/v1/donor/export/")
    assert r_exp.status_code == 200
    assert len(r_exp.data["alerts"]) == 1
    assert r_exp.data["alerts"][0]["id"] == str(a1.id)

    # Request fulfilled -> queues cancellation job; dispatch cancels PENDING alert a3.
    cancel_signals: list[tuple[str, str, int]] = []

    def _on_cancel(sender, request_id, status, alert_ids, **kwargs):
        cancel_signals.append((str(request_id), status, len(alert_ids)))

    request_cancellations_ready.connect(_on_cancel)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            r_ful = _auth_client(staff).post(f"/api/v1/hospital/requests/{req_id}/fulfill/")
            assert r_ful.status_code == 200
        assert ProcrastinateJob.objects.filter(queueing_lock=f"cancel:{req_id}").exists()
        with django_capture_on_commit_callbacks(execute=True):
            cancelled_count = dispatch_cancellation_alerts(
                req_id,
                closed_status=RequestStatus.FULFILLED,
            )
    finally:
        request_cancellations_ready.disconnect(_on_cancel)

    assert cancelled_count == 3
    assert cancel_signals == [(str(req_id), RequestStatus.FULFILLED, 3)]
    a3.refresh_from_db()
    assert a3.response_status == AlertResponse.CANCELLED
    assert a3.cancellation_sent_at is not None

    # Accepting a cancelled alert returns 409.
    assert (
        _auth_client(d3)
        .post(
            f"/api/v1/donor/alerts/{a3.id}/accept/",
            {"self_check_confirmed": True},
            format="json",
        )
        .status_code
        == 409
    )

    # Erasing donor 2 deletes their alert rows.
    assert _auth_client(d2).delete("/api/v1/donor/me/").status_code == 204
    assert not DonationAlert.objects.filter(id=a2.id).exists()


def test_matching_maintenance_reaps_stale_waves_expires_and_reopens(
    django_capture_on_commit_callbacks,
):
    city, hospital, _staff = _make_city_and_hospital()
    donor = _make_donor(city, phone="+237678000001", alias="ExpiringDonor")
    now = datetime.now(tz=UTC)

    # 1. Stale RUNNING wave (>5 min) on an active request.
    req_stale = _make_request(city, hospital)
    stale_wave = AlertWave.objects.create(
        request=req_stale,
        wave_number=1,
        radius_km=5,
        match_mode=MatchMode.ISOGROUP,
        status=WaveStatus.RUNNING,
        started_at=now - timedelta(minutes=10),
    )

    # 2. Overdue request with open PLEDGED pledge.
    req_exp = _make_request(city, hospital, expires_in_hours=1)
    req_exp.expires_at = now - timedelta(minutes=1)
    req_exp.active_pledge_count = 1
    req_exp.save(update_fields=["expires_at", "active_pledge_count"])
    exp_pledge = DonorPledge.objects.create(
        request=req_exp,
        donor=donor,
        donor_alias="ExpiringDonor",
        status=PledgeStatus.PLEDGED,
        checkin_code_hash="a" * 64,
        checkin_expires_at=now - timedelta(minutes=1),
        self_check_confirmed_at=now - timedelta(hours=1),
    )

    # 3. Open PAUSED_TARGET_MET request with an expired pledge -> should reopen to ACTIVE.
    req_reopen = _make_request(
        city, hospital, units_needed=1, status=RequestStatus.PAUSED_TARGET_MET
    )
    req_reopen.active_pledge_count = 2
    req_reopen.current_wave_number = 1
    req_reopen.save(update_fields=["active_pledge_count", "current_wave_number"])
    overdue_pledge = DonorPledge.objects.create(
        request=req_reopen,
        donor=donor,
        donor_alias="ExpiringDonor",
        status=PledgeStatus.PLEDGED,
        checkin_code_hash="b" * 64,
        checkin_expires_at=now - timedelta(minutes=5),
        self_check_confirmed_at=now - timedelta(hours=1),
    )

    # 4. Due active request with next_wave_at in the past.
    req_due = _make_request(city, hospital)
    req_due.next_wave_at = now - timedelta(minutes=2)
    req_due.save(update_fields=["next_wave_at"])

    reopened_events: list[str] = []

    def _on_activated(sender, request_id, reason, **kwargs):
        reopened_events.append(f"{request_id}:{reason}")

    request_activated.connect(_on_activated)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            counts = run_matching_maintenance(now=now)
    finally:
        request_activated.disconnect(_on_activated)

    assert counts["stale_waves_reaped"] == 1
    assert counts["requests_expired"] == 1
    assert counts["pledges_expired"] == 1
    assert counts["due_waves_enqueued"] >= 1

    stale_wave.refresh_from_db()
    assert stale_wave.status == WaveStatus.FAILED
    assert stale_wave.error_summary == "stale_worker_timeout"
    assert ProcrastinateJob.objects.filter(queueing_lock=f"wave:{req_stale.id}:1:rerun").exists()

    req_exp.refresh_from_db()
    exp_pledge.refresh_from_db()
    assert req_exp.status == RequestStatus.EXPIRED
    assert req_exp.active_pledge_count == 0
    assert exp_pledge.status == PledgeStatus.EXPIRED
    assert exp_pledge.checkin_code_hash == ""
    assert ProcrastinateJob.objects.filter(queueing_lock=f"cancel:{req_exp.id}").exists()

    req_reopen.refresh_from_db()
    overdue_pledge.refresh_from_db()
    assert req_reopen.status == RequestStatus.ACTIVE
    assert req_reopen.active_pledge_count == 1
    assert overdue_pledge.status == PledgeStatus.EXPIRED
    assert f"{req_reopen.id}:pledge_expired" in reopened_events

    assert ProcrastinateJob.objects.filter(queueing_lock=f"wave:{req_due.id}:1").exists()


def test_explain_candidate_query_uses_both_partial_gist_indexes():
    rng = random.Random(42)  # noqa: S311 — deterministic synthetic spatial test fixture
    city, hospital, _staff = _make_city_and_hospital()
    now = datetime.now(tz=UTC)
    all_groups = ("AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-")
    users = [
        User(
            role=UserRole.DONOR,
            display_name=f"D{i}",
            phone_bidx=f"{i:064x}",
            is_active=True,
        )
        for i in range(500)
    ]
    User.objects.bulk_create(users, batch_size=500)
    profiles = []
    for i, u in enumerate(users):
        home_lng = round((HOSP_LNG + rng.uniform(-0.45, 0.45)) / 0.003) * 0.003
        home_lat = round((HOSP_LAT + rng.uniform(-0.45, 0.45)) / 0.003) * 0.003
        work_pt = None
        if i % 2 == 0:
            work_lng = round((HOSP_LNG + rng.uniform(-0.45, 0.45)) / 0.003) * 0.003
            work_lat = round((HOSP_LAT + rng.uniform(-0.45, 0.45)) / 0.003) * 0.003
            work_pt = Point(work_lng, work_lat, srid=4326)
        profiles.append(
            DonorProfile(
                user=u,
                city=city,
                blood_group=all_groups[i % len(all_groups)],
                is_available=True,
                location_home=Point(home_lng, home_lat, srid=4326),
                location_work=work_pt,
                consented_at=now,
            )
        )
    DonorProfile.objects.bulk_create(profiles, batch_size=500)

    req = _make_request(city, hospital, blood_group="AB+")
    params = build_candidate_query_params(
        request_id=req.id,
        city_id=city.id,
        hospital_point=hospital.location,
        blood_groups=all_groups,
        radius_km=2,
        today=local_today(city),
        daily_alert_cap=2,
        limit=200,
    )

    with connection.cursor() as cursor:
        cursor.execute("ANALYZE donor_profiles;")
        cursor.execute("ANALYZE users;")
        cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS) {CANDIDATE_QUERY_SQL}", params)
        plan = "\n".join(row[0] for row in cursor.fetchall())

    assert "idx_donor_home_gist" in plan, plan
    assert "idx_donor_work_gist" in plan, plan
    assert "Seq Scan on donor_profiles" not in plan, plan
