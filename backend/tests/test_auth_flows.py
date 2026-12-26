"""Integration tests for Donor OTP, Staff/Admin Argon2 login, MFA, refresh rotation, and RBAC."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from django.conf import settings
from django.contrib.gis.geos import Point
from rest_framework.test import APIClient

from apps.accounts.models import OtpChallenge, RefreshToken, User, UserRole
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.models import AuditLog
from apps.notifications.sms import get_in_memory_sms_outbox

pytestmark = pytest.mark.django_db

_CODE_RE = re.compile(r"\b(\d{6})\b")


def _make_hospital(name: str = "Test Hospital") -> Hospital:
    city, _ = City.objects.get_or_create(
        slug="yaounde",
        defaults={
            "name_fr": "Yaoundé",
            "name_en": "Yaoundé",
            "center_point": Point(11.5167, 3.8667, srid=4326),
        },
    )
    return Hospital.objects.create(
        city=city,
        name=f"{name} {uuid.uuid4().hex[:6]}",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Mfoundi, Yaoundé",
        location=Point(11.5110, 3.8685, srid=4326),
    )


@pytest.fixture(autouse=True)
def _clear_sms_outbox():
    outbox = get_in_memory_sms_outbox()
    outbox.clear()
    yield
    outbox.clear()


def _extract_last_otp_code() -> str:
    outbox = get_in_memory_sms_outbox()
    assert outbox.messages, "Expected at least one SMS in memory outbox"
    match = _CODE_RE.search(outbox.messages[-1]["body"])
    assert match is not None
    return match.group(1)


def test_donor_otp_full_flow_and_no_raw_pii_leak() -> None:
    client = APIClient()
    raw_phone = "+237 670 22 33 44"

    req_resp = client.post(
        "/api/v1/auth/otp/request/",
        {"phone": raw_phone, "locale": "fr"},
        format="json",
    )
    assert req_resp.status_code == 200
    challenge_id = req_resp.data["challenge_id"]
    otp_code = _extract_last_otp_code()

    verify_resp = client.post(
        "/api/v1/auth/otp/verify/",
        {
            "challenge_id": challenge_id,
            "phone": "670223344",
            "code": otp_code,
            "display_name": "Amina",
        },
        format="json",
    )
    assert verify_resp.status_code == 200
    assert settings.REFRESH_COOKIE_NAME in verify_resp.cookies
    refresh_cookie = verify_resp.cookies[settings.REFRESH_COOKIE_NAME]
    assert refresh_cookie["httponly"] is True
    assert refresh_cookie["path"] == "/api/v1/auth/"

    access = verify_resp.data["access_token"]
    body_text = str(verify_resp.data)
    assert "670223344" not in body_text
    assert otp_code not in body_text
    assert "phone_enc" not in body_text
    assert "phone_bidx" not in body_text

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me_resp = client.get("/api/v1/auth/me/")
    assert me_resp.status_code == 200
    assert me_resp.data["role"] == UserRole.DONOR
    assert me_resp.data["phone_masked"] == "+237******344"
    assert "670223344" not in str(me_resp.data)

    # Ensure audit logs contain zero raw phone or OTP values.
    all_audit = str(list(AuditLog.objects.values_list("metadata_json", flat=True)))
    assert "670223344" not in all_audit
    assert otp_code not in all_audit


def test_otp_wrong_code_commits_attempts_and_locks_at_max() -> None:
    client = APIClient()
    req_resp = client.post(
        "/api/v1/auth/otp/request/",
        {"phone": "690112233", "locale": "en"},
        format="json",
    )
    assert req_resp.status_code == 200
    challenge_id = req_resp.data["challenge_id"]
    real_code = _extract_last_otp_code()
    wrong_code = "000000" if real_code != "000000" else "999999"

    for attempt in range(1, 6):
        resp = client.post(
            "/api/v1/auth/otp/verify/",
            {"challenge_id": challenge_id, "phone": "690112233", "code": wrong_code},
            format="json",
        )
        assert resp.status_code == 401
        challenge = OtpChallenge.objects.get(id=challenge_id)
        assert challenge.attempts == attempt

    # Even the correct code must now fail because challenge is locked at 5 attempts.
    locked_resp = client.post(
        "/api/v1/auth/otp/verify/",
        {"challenge_id": challenge_id, "phone": "690112233", "code": real_code},
        format="json",
    )
    assert locked_resp.status_code == 401


def test_otp_expired_rejected() -> None:
    client = APIClient()
    req_resp = client.post("/api/v1/auth/otp/request/", {"phone": "691445566"}, format="json")
    challenge_id = req_resp.data["challenge_id"]
    code = _extract_last_otp_code()

    OtpChallenge.objects.filter(id=challenge_id).update(
        expires_at=datetime.now(tz=UTC) - timedelta(seconds=5),
    )
    resp = client.post(
        "/api/v1/auth/otp/verify/",
        {"challenge_id": challenge_id, "phone": "691445566", "code": code},
        format="json",
    )
    assert resp.status_code == 401


def test_otp_request_rate_limit_blocks_fourth_send() -> None:
    client = APIClient()
    for _ in range(3):
        assert (
            client.post(
                "/api/v1/auth/otp/request/", {"phone": "692778899"}, format="json"
            ).status_code
            == 200
        )
    fourth = client.post("/api/v1/auth/otp/request/", {"phone": "692778899"}, format="json")
    assert fourth.status_code == 429


def test_staff_login_lockout_and_mfa_flow() -> None:
    hospital_id = _make_hospital("HCY MFA").id
    User.objects.create_staff_user(
        email="nurse@hcy.cm",
        password="StrongPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=hospital_id,
        display_name="Nurse Claire",
    )
    client = APIClient()

    # Successful login without MFA yet.
    ok_resp = client.post(
        "/api/v1/auth/login/",
        {"email": "nurse@hcy.cm", "password": "StrongPassword123!"},
        format="json",
    )
    assert ok_resp.status_code == 200
    assert ok_resp.data["mfa_required"] is False
    access = ok_resp.data["access_token"]
    assert "nurse@hcy.cm" not in str(ok_resp.data)

    # Enroll MFA and verify with live TOTP code.
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    enroll_resp = client.post("/api/v1/auth/mfa/enroll/")
    assert enroll_resp.status_code == 200
    secret = enroll_resp.data["secret"]
    totp = pyotp.TOTP(secret)

    confirm_resp = client.post("/api/v1/auth/mfa/verify/", {"code": totp.now()}, format="json")
    assert confirm_resp.status_code == 200
    assert confirm_resp.data["mfa_enabled"] is True

    # Next login must return mfa_required=True + challenge token (no refresh cookie yet).
    anon = APIClient()
    mfa_login = anon.post(
        "/api/v1/auth/login/",
        {"email": "nurse@hcy.cm", "password": "StrongPassword123!"},
        format="json",
    )
    assert mfa_login.status_code == 200
    assert mfa_login.data["mfa_required"] is True
    assert settings.REFRESH_COOKIE_NAME not in mfa_login.cookies
    challenge_token = mfa_login.data["mfa_challenge_token"]

    mfa_finish = anon.post(
        "/api/v1/auth/mfa/verify/",
        {"mfa_challenge_token": challenge_token, "code": totp.now()},
        format="json",
    )
    assert mfa_finish.status_code == 200
    assert mfa_finish.data["access_token"]
    assert settings.REFRESH_COOKIE_NAME in mfa_finish.cookies


def test_staff_login_locks_after_five_failed_attempts() -> None:
    User.objects.create_staff_user(
        email="doc@hcy.cm",
        password="CorrectPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=_make_hospital("HCY Lockout").id,
    )
    client = APIClient()
    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/login/",
            {"email": "doc@hcy.cm", "password": "WrongPassword!"},
            format="json",
        )
        assert resp.status_code == 401

    locked = client.post(
        "/api/v1/auth/login/",
        {"email": "doc@hcy.cm", "password": "CorrectPassword123!"},
        format="json",
    )
    assert locked.status_code == 429


def test_refresh_rotation_grace_window_and_post_grace_family_revocation() -> None:
    client = APIClient()
    req = client.post("/api/v1/auth/otp/request/", {"phone": "695001122"}, format="json")
    code = _extract_last_otp_code()
    verify = client.post(
        "/api/v1/auth/otp/verify/",
        {"challenge_id": req.data["challenge_id"], "phone": "695001122", "code": code},
        format="json",
    )
    old_raw = verify.cookies[settings.REFRESH_COOKIE_NAME].value

    # First rotation succeeds and issues a new cookie.
    client.cookies[settings.REFRESH_COOKIE_NAME] = old_raw
    rot1 = client.post("/api/v1/auth/refresh/")
    assert rot1.status_code == 200
    new_raw = rot1.cookies[settings.REFRESH_COOKIE_NAME].value
    assert new_raw != old_raw

    # Concurrent tab replay within 15s grace window succeeds WITHOUT revoking the family.
    client.cookies[settings.REFRESH_COOKIE_NAME] = old_raw
    grace_resp = client.post("/api/v1/auth/refresh/")
    assert grace_resp.status_code == 200
    assert RefreshToken.objects.filter(revoked_at__isnull=False).count() == 0

    # Simulate token rotated > 15s ago -> replay MUST revoke entire family.
    RefreshToken.objects.filter(rotated_at__isnull=False).update(
        rotated_at=datetime.now(tz=UTC) - timedelta(seconds=30),
    )
    client.cookies[settings.REFRESH_COOKIE_NAME] = old_raw
    reuse_resp = client.post("/api/v1/auth/refresh/")
    assert reuse_resp.status_code == 401
    assert RefreshToken.objects.filter(revoked_at__isnull=True).count() == 0
    assert AuditLog.objects.filter(action="auth.token.reuse_detected").exists()

    # The newer token in the same family must now also be rejected.
    client.cookies[settings.REFRESH_COOKIE_NAME] = new_raw
    after_revoke = client.post("/api/v1/auth/refresh/")
    assert after_revoke.status_code == 401


def test_logout_revokes_family_and_clears_cookie() -> None:
    client = APIClient()
    req = client.post("/api/v1/auth/otp/request/", {"phone": "696112233"}, format="json")
    code = _extract_last_otp_code()
    verify = client.post(
        "/api/v1/auth/otp/verify/",
        {"challenge_id": req.data["challenge_id"], "phone": "696112233", "code": code},
        format="json",
    )
    raw_refresh = verify.cookies[settings.REFRESH_COOKIE_NAME].value
    access = verify.data["access_token"]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    client.cookies[settings.REFRESH_COOKIE_NAME] = raw_refresh
    logout_resp = client.post("/api/v1/auth/logout/")
    assert logout_resp.status_code == 204
    assert logout_resp.cookies[settings.REFRESH_COOKIE_NAME].value == ""
    assert RefreshToken.objects.filter(revoked_at__isnull=True).count() == 0


def test_admin_audit_logs_rbac_and_cursor_pagination() -> None:
    admin = User.objects.create_staff_user(
        email="admin@metsie-maya.cm",
        password="AdminPassword123!",
        role=UserRole.PLATFORM_ADMIN,
    )
    staff = User.objects.create_staff_user(
        email="staff@hcy.cm",
        password="StaffPassword123!",
        role=UserRole.HOSPITAL_STAFF,
        hospital_id=_make_hospital("HCY Audit").id,
    )
    donor = User.objects.create_donor(phone="+237699887766")

    anon = APIClient()
    assert anon.get("/api/v1/admin/audit-logs/").status_code == 401

    from apps.accounts.tokens import mint_access_token

    for user in (donor, staff):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
        assert c.get("/api/v1/admin/audit-logs/").status_code == 403

    admin_client = APIClient()
    admin_client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(admin)}")
    resp = admin_client.get("/api/v1/admin/audit-logs/?limit=10")
    assert resp.status_code == 200
    assert "results" in resp.data and "next" in resp.data and "previous" in resp.data

    bad_filter = admin_client.get("/api/v1/admin/audit-logs/?hospital_id=not-a-uuid")
    assert bad_filter.status_code == 400
