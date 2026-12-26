"""Integration tests for Cities, Hospitals, FK promotion, RBAC, seed idempotency, and audit."""

from __future__ import annotations

import uuid

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.db import IntegrityError, connection
from django.db.models.deletion import ProtectedError
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts.models import User, UserRole
from apps.accounts.permissions import IsVerifiedHospitalStaff
from apps.accounts.tokens import mint_access_token
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.models import AuditLog

pytestmark = pytest.mark.django_db


def _make_city(slug: str = "yaounde", *, is_active: bool = True) -> City:
    return City.objects.create(
        slug=slug,
        name_fr=slug.title(),
        name_en=slug.title(),
        timezone="Africa/Douala",
        center_point=Point(11.5167, 3.8667, srid=4326),
        is_active=is_active,
    )


def _make_hospital(
    city: City,
    *,
    name: str | None = None,
    status: str = HospitalStatus.PENDING,
    facility_type: str = FacilityType.HOSPITAL,
    license_reference: str = "LIC-SECRET-123",
    lon: float = 11.5110,
    lat: float = 3.8685,
) -> Hospital:
    return Hospital.objects.create(
        city=city,
        name=name or f"Facility {uuid.uuid4().hex[:6]}",
        facility_type=facility_type,
        status=status,
        address_text="Quartier Mfoundi, Yaoundé",
        public_phone="+237222200000",
        license_reference=license_reference,
        location=Point(lon, lat, srid=4326),
    )


def _make_admin(email: str = "admin@metsie-maya.cm") -> User:
    return User.objects.create_staff_user(
        email=email,
        password="StrongAdminPassword123!",
        role=UserRole.PLATFORM_ADMIN,
    )


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
    return client


def test_user_hospital_fk_integrity_and_protect() -> None:
    from django.db import transaction

    # Nonexistent hospital UUID must fail FK integrity check (Django Postgres FKs are deferred).
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create_staff_user(
                email="orphan@hcy.cm",
                password="StrongPassword123!",
                role=UserRole.HOSPITAL_STAFF,
                hospital_id=uuid.uuid4(),
            )
            connection.check_constraints()

    city = _make_city()
    hospital = _make_hospital(city, status=HospitalStatus.VERIFIED)
    User.objects.create_staff_user(
        email="coord@hcy.cm",
        password="StrongPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hospital.id,
    )

    # Deleting a hospital with assigned staff must raise ProtectedError.
    with pytest.raises(ProtectedError):
        hospital.delete()


def test_is_verified_hospital_staff_permission() -> None:
    city = _make_city()
    factory = APIRequestFactory()
    perm = IsVerifiedHospitalStaff()

    for h_status, expected in [
        (HospitalStatus.VERIFIED, True),
        (HospitalStatus.PENDING, False),
        (HospitalStatus.SUSPENDED, False),
    ]:
        hospital = _make_hospital(city, status=h_status)
        staff = User.objects.create_staff_user(
            email=f"staff-{h_status.lower()}@hcy.cm",
            password="StrongPassword123!",
            role=UserRole.HOSPITAL_STAFF,
            hospital_id=hospital.id,
        )
        req = factory.get("/api/v1/hospital/queue/")
        req.user = staff
        assert perm.has_permission(req, None) is expected


def test_public_cities_and_verified_hospitals_endpoints() -> None:
    yaounde = _make_city("yaounde", is_active=True)
    _make_city("douala", is_active=False)

    verified = _make_hospital(
        yaounde,
        name="Alpha Hospital",
        status=HospitalStatus.VERIFIED,
        license_reference="PRIVATE-LICENSE-XYZ",
    )
    _make_hospital(yaounde, name="Beta Pending", status=HospitalStatus.PENDING)
    _make_hospital(yaounde, name="Gamma Suspended", status=HospitalStatus.SUSPENDED)

    anon = APIClient()

    cities_resp = anon.get("/api/v1/cities/")
    assert cities_resp.status_code == 200
    slugs = [c["slug"] for c in cities_resp.data["results"]]
    assert slugs == ["yaounde"]

    hosp_resp = anon.get("/api/v1/cities/yaounde/hospitals/")
    assert hosp_resp.status_code == 200
    results = hosp_resp.data["results"]
    assert len(results) == 1
    assert results[0]["id"] == str(verified.id)
    assert results[0]["name"] == "Alpha Hospital"
    # Verify private/admin-only fields are never leaked publicly.
    for forbidden in (
        "license_reference",
        "verified_by",
        "verified_at",
        "suspension_reason",
        "status",
    ):
        assert forbidden not in results[0]
    assert "PRIVATE-LICENSE-XYZ" not in str(hosp_resp.data)

    # Inactive or unknown city returns 404.
    assert anon.get("/api/v1/cities/douala/hospitals/").status_code == 404
    assert anon.get("/api/v1/cities/unknown-city/hospitals/").status_code == 404


def test_admin_endpoints_rbac() -> None:
    city = _make_city()
    hospital = _make_hospital(city, status=HospitalStatus.PENDING)
    donor = User.objects.create_donor(phone="+237677001122")
    staff = User.objects.create_staff_user(
        email="staff@hcy.cm",
        password="StrongPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hospital.id,
    )

    anon = APIClient()
    endpoints = [
        ("get", "/api/v1/admin/summary/"),
        ("get", "/api/v1/admin/cities/"),
        ("get", "/api/v1/admin/hospitals/"),
        ("post", f"/api/v1/admin/hospitals/{hospital.id}/verify/"),
        ("post", f"/api/v1/admin/hospitals/{hospital.id}/suspend/"),
    ]
    for method, url in endpoints:
        assert getattr(anon, method)(url).status_code == 401
        assert getattr(_auth_client(donor), method)(url).status_code == 403
        assert getattr(_auth_client(staff), method)(url).status_code == 403


def test_admin_city_crud_and_validation() -> None:
    admin = _make_admin()
    client = _auth_client(admin)

    # Reject non-increasing wave radii, invalid timezone, out-of-range coordinates.
    bad_wave = client.post(
        "/api/v1/admin/cities/",
        {
            "slug": "bafoussam",
            "name_fr": "Bafoussam",
            "name_en": "Bafoussam",
            "center_lat": 5.477,
            "center_lng": 10.417,
            "wave_radii_km": [10, 5, 20],
        },
        format="json",
    )
    assert bad_wave.status_code == 400

    bad_tz = client.post(
        "/api/v1/admin/cities/",
        {
            "slug": "bafoussam",
            "name_fr": "Bafoussam",
            "name_en": "Bafoussam",
            "timezone": "Mars/Olympus",
            "center_lat": 5.477,
            "center_lng": 10.417,
        },
        format="json",
    )
    assert bad_tz.status_code == 400

    bad_lat = client.post(
        "/api/v1/admin/cities/",
        {
            "slug": "bafoussam",
            "name_fr": "Bafoussam",
            "name_en": "Bafoussam",
            "center_lat": 120.0,
            "center_lng": 10.417,
        },
        format="json",
    )
    assert bad_lat.status_code == 400

    create_resp = client.post(
        "/api/v1/admin/cities/",
        {
            "slug": "bafoussam",
            "name_fr": "Bafoussam",
            "name_en": "Bafoussam",
            "timezone": "Africa/Douala",
            "center_lat": 5.477,
            "center_lng": 10.417,
            "wave_radii_km": [5, 12, 25],
            "is_active": False,
        },
        format="json",
    )
    assert create_resp.status_code == 201
    city_id = create_resp.data["id"]
    assert AuditLog.objects.filter(action="admin.city.created", target_id=city_id).exists()

    patch_resp = client.patch(
        f"/api/v1/admin/cities/{city_id}/",
        {"is_active": True, "daily_alert_cap": 3},
        format="json",
    )
    assert patch_resp.status_code == 200
    assert patch_resp.data["is_active"] is True
    assert patch_resp.data["daily_alert_cap"] == 3
    assert AuditLog.objects.filter(action="admin.city.updated", target_id=city_id).exists()


def test_admin_hospital_lifecycle_audit_and_summary() -> None:
    city = _make_city("yaounde", is_active=True)
    admin = _make_admin()
    client = _auth_client(admin)

    create_resp = client.post(
        "/api/v1/admin/hospitals/",
        {
            "city_id": str(city.id),
            "name": "Hôpital Jamot (Test)",
            "facility_type": FacilityType.HOSPITAL,
            "address_text": "Mballa II, Yaoundé",
            "public_phone": "+237222211111",
            "license_reference": "LIC-JAMOT-01",
            "lat": 3.8902,
            "lng": 11.5231,
        },
        format="json",
    )
    assert create_resp.status_code == 201
    hid = create_resp.data["id"]
    assert create_resp.data["status"] == HospitalStatus.PENDING
    assert AuditLog.objects.filter(action="admin.hospital.created", target_id=hid).exists()

    # Verify PENDING -> VERIFIED
    v1 = client.post(f"/api/v1/admin/hospitals/{hid}/verify/")
    assert v1.status_code == 200
    assert v1.data["status"] == HospitalStatus.VERIFIED
    assert v1.data["verified_by_id"] == str(admin.id)
    assert v1.data["verified_at"] is not None
    assert AuditLog.objects.filter(action="admin.hospital.verified", target_id=hid).exists()

    # Double verify -> 409 Conflict
    v2 = client.post(f"/api/v1/admin/hospitals/{hid}/verify/")
    assert v2.status_code == 409
    assert v2.data["code"] == "hospital_already_verified"

    # Suspend VERIFIED -> SUSPENDED
    s1 = client.post(
        f"/api/v1/admin/hospitals/{hid}/suspend/",
        {"reason": "License renewal pending"},
        format="json",
    )
    assert s1.status_code == 200
    assert s1.data["status"] == HospitalStatus.SUSPENDED
    assert s1.data["suspension_reason"] == "License renewal pending"
    assert AuditLog.objects.filter(action="admin.hospital.suspended", target_id=hid).exists()

    # Double suspend -> 409 Conflict
    s2 = client.post(f"/api/v1/admin/hospitals/{hid}/suspend/")
    assert s2.status_code == 409
    assert s2.data["code"] == "hospital_already_suspended"

    # Re-verify SUSPENDED -> VERIFIED
    v3 = client.post(f"/api/v1/admin/hospitals/{hid}/verify/")
    assert v3.status_code == 200
    assert v3.data["status"] == HospitalStatus.VERIFIED
    assert v3.data["suspension_reason"] == ""

    # Summary aggregate counts
    summary = client.get("/api/v1/admin/summary/")
    assert summary.status_code == 200
    assert summary.data["cities_active"] == 1
    assert summary.data["hospitals_verified"] == 1
    assert summary.data["hospitals_pending"] == 0
    assert summary.data["hospitals_suspended"] == 0

    # Status filter validation
    assert client.get("/api/v1/admin/hospitals/?status=BOGUS").status_code == 400
    filtered = client.get("/api/v1/admin/hospitals/?status=VERIFIED&city_slug=yaounde")
    assert filtered.status_code == 200
    assert len(filtered.data["results"]) == 1


def test_seed_yaounde_command_is_idempotent_and_indexes_exist() -> None:
    call_command("seed_yaounde")
    call_command("seed_yaounde")

    assert City.objects.count() == 2
    assert City.objects.filter(slug="yaounde", is_active=True).exists()
    assert City.objects.filter(slug="douala", is_active=False).exists()
    assert Hospital.objects.count() == 6
    assert Hospital.objects.filter(status=HospitalStatus.VERIFIED).count() == 5
    assert Hospital.objects.filter(status=HospitalStatus.PENDING).count() == 1

    # Confirm expected B-tree and GiST indexes exist in PostgreSQL catalog.
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE tablename = 'hospitals';
            """
        )
        indexes = {row[0]: row[1] for row in cursor.fetchall()}

    assert "idx_hospitals_city_status_name" in indexes
    assert "idx_hospitals_status_created" in indexes
    assert any("using gist" in idxdef.lower() for idxdef in indexes.values())
