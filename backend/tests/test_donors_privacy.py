"""Tests for DonorProfile, privacy grid snapping, eligibility math, export, erasure, and RBAC."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import OtpChallenge, OtpPurpose, RefreshToken, User, UserRole
from apps.accounts.tokens import mint_access_token
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.audit import scrub_metadata
from apps.core.crypto import blind_index
from apps.core.models import AuditLog
from apps.donors.eligibility import (
    compute_next_eligible_at,
    effective_cooldown_days,
    local_today,
)
from apps.donors.geo import (
    PRIVACY_GRID_STEP_DEG,
    distance_band_km,
    snap_coordinate_to_grid,
)
from apps.donors.models import BloodGroup, BloodGroupStatus, DonorProfile, SexForCooldown
from apps.donors.signals import donor_erasing, donor_export_collect

pytestmark = pytest.mark.django_db


def _make_city(slug: str = "yaounde", *, is_active: bool = True) -> City:
    city, _ = City.objects.get_or_create(
        slug=slug,
        defaults={
            "name_fr": slug.title(),
            "name_en": slug.title(),
            "timezone": "Africa/Douala",
            "center_point": Point(11.5167, 3.8667, srid=4326),
            "cooldown_male_days": 90,
            "cooldown_female_days": 120,
            "cooldown_unspecified_days": 120,
            "is_active": is_active,
        },
    )
    return city


def _make_donor(phone: str = "+237670112233", display_name: str = "Amina") -> User:
    return User.objects.create_donor(phone=phone, display_name=display_name)


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
    return client


def test_privacy_grid_snapping_and_distance_bands() -> None:
    raw_lat, raw_lng = 3.868512, 11.511427
    s_lat, s_lng = snap_coordinate_to_grid(raw_lat, raw_lng)

    assert abs(s_lat - raw_lat) <= (PRIVACY_GRID_STEP_DEG / 2) + 1e-6
    assert abs(s_lng - raw_lng) <= (PRIVACY_GRID_STEP_DEG / 2) + 1e-6
    assert round(s_lat / PRIVACY_GRID_STEP_DEG, 6).is_integer()
    assert round(s_lng / PRIVACY_GRID_STEP_DEG, 6).is_integer()
    assert (s_lat, s_lng) != (raw_lat, raw_lng)

    with pytest.raises(ValueError):
        snap_coordinate_to_grid(95.0, 11.5)
    with pytest.raises(ValueError):
        snap_coordinate_to_grid(3.8, -200.0)

    assert distance_band_km(500) == "< 2 km"
    assert distance_band_km(3500) == "< 5 km"
    assert distance_band_km(8000) == "< 10 km"
    assert distance_band_km(14000) == "< 15 km"
    assert distance_band_km(25000) == "< 30 km"
    assert distance_band_km(45000) == "30+ km"


def test_data_minimization_schema_forbids_sensitive_lab_fields() -> None:
    forbidden_terms = (
        "hiv",
        "hepatitis",
        "hbv",
        "hcv",
        "syphilis",
        "lab",
        "diagnosis",
        "reason",
        "cni",
        "national_id",
    )
    field_names = [field.name.lower() for field in DonorProfile._meta.get_fields()]
    for name in field_names:
        tokens = set(name.split("_"))
        for term in forbidden_terms:
            assert term not in tokens and name != term, f"Forbidden health/ID field: {name}"


def test_cooldown_and_eligibility_math() -> None:
    city = _make_city()
    assert effective_cooldown_days(SexForCooldown.MALE, None, city=city) == 90
    assert effective_cooldown_days(SexForCooldown.FEMALE, None, city=city) == 120
    assert effective_cooldown_days(SexForCooldown.UNSPECIFIED, None, city=city) == 120
    assert effective_cooldown_days(SexForCooldown.MALE, 150, city=city) == 150
    assert effective_cooldown_days(SexForCooldown.MALE, 60, city=city) == 90

    last_don = date(2026, 1, 1)
    assert compute_next_eligible_at(
        last_donation_at=last_don,
        eligible_after=None,
        sex_for_cooldown=SexForCooldown.MALE,
        custom_cooldown_days=None,
        city=city,
    ) == date(2026, 4, 1)

    deferral = date(2026, 5, 10)
    assert (
        compute_next_eligible_at(
            last_donation_at=last_don,
            eligible_after=deferral,
            sex_for_cooldown=SexForCooldown.MALE,
            custom_cooldown_days=None,
            city=city,
        )
        == deferral
    )
    assert (
        compute_next_eligible_at(
            last_donation_at=None,
            eligible_after=None,
            sex_for_cooldown=SexForCooldown.UNSPECIFIED,
            custom_cooldown_days=None,
            city=city,
        )
        is None
    )


def test_donor_rbac_blocks_anon_staff_and_admin() -> None:
    city = _make_city()
    hospital = Hospital.objects.create(
        city=city,
        name="HCY RBAC",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Mfoundi",
        location=Point(11.5110, 3.8685, srid=4326),
    )
    staff = User.objects.create_staff_user(
        email="staff-donor-rbac@hcy.cm",
        password="StrongPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hospital.id,
    )
    admin = User.objects.create_staff_user(
        email="admin-donor-rbac@metsie-maya.cm",
        password="StrongPassword123!",
        role=UserRole.PLATFORM_ADMIN,
    )

    anon = APIClient()
    calls = [
        ("get", "/api/v1/donor/profile/"),
        ("patch", "/api/v1/donor/profile/"),
        ("put", "/api/v1/donor/availability/"),
        ("put", "/api/v1/donor/location/"),
        ("get", "/api/v1/donor/export/"),
        ("delete", "/api/v1/donor/me/"),
    ]
    for method, url in calls:
        assert getattr(anon, method)(url).status_code == 401
        assert getattr(_auth_client(staff), method)(url).status_code == 403
        assert getattr(_auth_client(admin), method)(url).status_code == 403


def test_donor_onboarding_snapping_availability_and_blood_group_reset() -> None:
    city = _make_city("yaounde", is_active=True)
    _make_city("douala", is_active=False)
    donor = _make_donor("+237671223344")
    client = _auth_client(donor)

    # Initial GET auto-creates profile linked to active pilot city.
    get_resp = client.get("/api/v1/donor/profile/")
    assert get_resp.status_code == 200
    assert get_resp.data["city_slug"] == "yaounde"
    assert get_resp.data["blood_group"] == BloodGroup.UNKNOWN
    assert get_resp.data["is_available"] is False
    assert get_resp.data["eligible_for_urgent_alerts"] is False

    # Cannot enable availability before consent + home pin.
    fail_avail = client.put("/api/v1/donor/availability/", {"is_available": True}, format="json")
    assert fail_avail.status_code == 400
    assert "consent" in fail_avail.data["details"]["missing"]
    assert "home_pin" in fail_avail.data["details"]["missing"]

    # Reject custom cooldown shorter than policy minimum and future last_donation_at.
    bad_cd = client.patch(
        "/api/v1/donor/profile/",
        {"sex_for_cooldown": SexForCooldown.FEMALE, "custom_cooldown_days": 90},
        format="json",
    )
    assert bad_cd.status_code == 400
    future_date = (local_today(city) + timedelta(days=5)).isoformat()
    bad_date = client.patch(
        "/api/v1/donor/profile/",
        {"last_donation_at": future_date},
        format="json",
    )
    assert bad_date.status_code == 400

    # Complete profile with consent and simulate hospital verification badge.
    past_date = (local_today(city) - timedelta(days=150)).isoformat()
    upd = client.patch(
        "/api/v1/donor/profile/",
        {
            "display_name": "Amina K.",
            "preferred_locale": "en",
            "blood_group": BloodGroup.O_POS,
            "sex_for_cooldown": SexForCooldown.MALE,
            "last_donation_at": past_date,
            "consent_version": "1.0",
        },
        format="json",
    )
    assert upd.status_code == 200
    assert upd.data["consented_at"] is not None
    assert upd.data["is_eligible_now"] is True

    DonorProfile.objects.filter(user=donor).update(
        blood_group_status=BloodGroupStatus.HOSPITAL_VERIFIED,
    )
    # Self-editing blood_group MUST reset HOSPITAL_VERIFIED -> SELF_DECLARED.
    changed = client.patch(
        "/api/v1/donor/profile/",
        {"blood_group": BloodGroup.O_NEG},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.data["blood_group"] == BloodGroup.O_NEG
    assert changed.data["blood_group_status"] == BloodGroupStatus.SELF_DECLARED

    # Partial coordinate pair rejected.
    assert (
        client.put("/api/v1/donor/location/", {"home_lat": 3.8685}, format="json").status_code
        == 400
    )
    assert (
        client.put(
            "/api/v1/donor/location/",
            {"work_lat": 3.89, "work_lng": 11.51, "clear_work": True},
            format="json",
        ).status_code
        == 400
    )

    # Save raw coordinates; confirm PostGIS persists snapped values only and audit omits coords.
    raw_lat, raw_lng = 3.868512, 11.511427
    exp_lat, exp_lng = snap_coordinate_to_grid(raw_lat, raw_lng)
    loc_resp = client.put(
        "/api/v1/donor/location/",
        {
            "home_lat": raw_lat,
            "home_lng": raw_lng,
            "work_lat": 3.891711,
            "work_lng": 11.512922,
        },
        format="json",
    )
    assert loc_resp.status_code == 200
    assert loc_resp.data["home_lat"] == exp_lat
    assert loc_resp.data["home_lng"] == exp_lng
    assert loc_resp.data["grid_resolution_m"] == 330

    db_profile = DonorProfile.objects.get(user=donor)
    assert round(db_profile.location_home.y, 6) == exp_lat
    assert round(db_profile.location_home.x, 6) == exp_lng

    loc_audit = AuditLog.objects.filter(action="donor.location.updated", target_id=str(donor.id))
    assert loc_audit.exists()
    meta = loc_audit.first().metadata_json
    assert meta == {"has_work_pin": True}
    assert "3.8685" not in str(meta)

    # Clear work pin works.
    clear_resp = client.put("/api/v1/donor/location/", {"clear_work": True}, format="json")
    assert clear_resp.status_code == 200
    assert clear_resp.data["work_lat"] is None
    assert clear_resp.data["work_lng"] is None

    # Now enabling availability succeeds and donor becomes alert-eligible.
    avail_resp = client.put("/api/v1/donor/availability/", {"is_available": True}, format="json")
    assert avail_resp.status_code == 200
    assert avail_resp.data["is_available"] is True
    assert avail_resp.data["eligible_for_urgent_alerts"] is True
    assert avail_resp.data["ineligibility_reasons"] == []

    # Verify audit scrubber preserves new non-PII keys.
    assert scrub_metadata({"is_available": True, "has_work_pin": False, "consent_version": "1.0"})


def test_donor_export_rate_limit_and_signal_extension() -> None:
    _make_city()
    donor = _make_donor("+237672334455")
    client = _auth_client(donor)

    def _mock_export_receiver(sender, user, **kwargs):
        if user.id == donor.id:
            return {"donations": [{"id": "don-1"}]}
        return {}

    donor_export_collect.connect(_mock_export_receiver)
    try:
        resp = client.get("/api/v1/donor/export/")
        assert resp.status_code == 200
        assert resp.data["schema_version"] == "1.0"
        assert resp.data["account"]["phone"] == "+237672334455"
        assert resp.data["donations"] == [{"id": "don-1"}]
        assert resp.data["alerts"] == []
        assert resp.data["pledges"] == []
        assert AuditLog.objects.filter(
            action="donor.data.exported", target_id=str(donor.id)
        ).exists()

        # 4 more allowed (total 5/hour), 6th returns 429.
        for _ in range(4):
            assert client.get("/api/v1/donor/export/").status_code == 200
        assert client.get("/api/v1/donor/export/").status_code == 429
    finally:
        donor_export_collect.disconnect(_mock_export_receiver)


def test_donor_erasure_wipes_pii_fires_signal_and_allows_resignup() -> None:
    _make_city()
    raw_phone = "+237673445566"
    phone_bidx = blind_index(raw_phone, purpose="phone")
    donor = _make_donor(raw_phone, display_name="Jean")
    client = _auth_client(donor)

    client.patch(
        "/api/v1/donor/profile/",
        {"blood_group": BloodGroup.A_POS, "consent_version": "1.0"},
        format="json",
    )
    from datetime import UTC, datetime

    RefreshToken.objects.create(
        user=donor,
        token_hash="f" * 64,
        expires_at=datetime(2030, 1, 1, tzinfo=UTC),
    )
    OtpChallenge.objects.create(
        phone_bidx=phone_bidx,
        purpose=OtpPurpose.DONOR_LOGIN,
        code_hash="e" * 64,
        expires_at=datetime(2030, 1, 1, tzinfo=UTC),
    )

    signal_called: list[str] = []

    def _on_erase(sender, user, now, **kwargs):
        signal_called.append(str(user.id))

    donor_erasing.connect(_on_erase)
    try:
        del_resp = client.delete("/api/v1/donor/me/")
    finally:
        donor_erasing.disconnect(_on_erase)

    assert del_resp.status_code == 204
    assert signal_called == [str(donor.id)]
    assert not DonorProfile.objects.filter(user_id=donor.id).exists()
    assert not RefreshToken.objects.filter(user_id=donor.id).exists()
    assert not OtpChallenge.objects.filter(phone_bidx=phone_bidx).exists()

    erased = User.objects.get(id=donor.id)
    assert erased.phone_enc is None
    assert erased.phone_bidx is None
    assert erased.display_name == ""
    assert erased.is_active is False
    assert erased.deleted_at is not None

    audit = AuditLog.objects.filter(action="donor.account.erased", target_id=str(donor.id)).first()
    assert audit is not None
    assert "673445566" not in str(audit.metadata_json)

    # Old JWT immediately rejected.
    assert client.get("/api/v1/auth/me/").status_code == 401

    # Same phone can cleanly re-register fresh.
    new_donor = User.objects.create_donor(phone=raw_phone, display_name="Jean New")
    assert new_donor.id != donor.id


def test_donor_profiles_postgis_partial_indexes_and_no_duplicates() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE tablename = 'donor_profiles';
            """
        )
        indexes = {row[0]: row[1] for row in cursor.fetchall()}

    assert "idx_donor_home_gist" in indexes
    assert "using gist" in indexes["idx_donor_home_gist"].lower()
    assert "where" in indexes["idx_donor_home_gist"].lower()

    assert "idx_donor_work_gist" in indexes
    assert "using gist" in indexes["idx_donor_work_gist"].lower()
    assert "where" in indexes["idx_donor_work_gist"].lower()

    assert "idx_donor_match_btree" in indexes
    assert "where" in indexes["idx_donor_match_btree"].lower()

    # Ensure GeoDjango did NOT emit redundant unconditional GiST indexes.
    gist_names = [name for name, d in indexes.items() if "using gist" in d.lower()]
    assert sorted(gist_names) == ["idx_donor_home_gist", "idx_donor_work_gist"]


def test_seed_yaounde_synthetic_donors_idempotent_and_snapped() -> None:
    call_command("seed_yaounde", synthetic_donors=25, force=True)
    call_command("seed_yaounde", synthetic_donors=25, force=True)

    assert DonorProfile.objects.count() == 25
    for profile in DonorProfile.objects.all():
        assert profile.location_home is not None
        assert round(profile.location_home.y / PRIVACY_GRID_STEP_DEG, 5).is_integer()
        assert round(profile.location_home.x / PRIVACY_GRID_STEP_DEG, 5).is_integer()
