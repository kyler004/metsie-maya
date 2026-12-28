"""Tests for GSM-7 templates, jittered retry, Push/SMS adapters, and fallback orchestration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from django.contrib.gis.geos import Point
from procrastinate.contrib.django.models import ProcrastinateJob
from pywebpush import WebPushException
from rest_framework.test import APIClient

from apps.accounts.models import LocaleChoice, User
from apps.accounts.tokens import mint_access_token
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.crypto import hash_token_sha256
from apps.donors.models import BloodGroup, DonorProfile
from apps.matching.models import (
    AlertChannel,
    AlertWave,
    DeliveryStatus,
    DonationAlert,
    MatchMode,
    WaveStatus,
)
from apps.matching.services import dispatch_cancellation_alerts, execute_alert_wave
from apps.notifications.models import PushSubscription
from apps.notifications.push import VapidWebPushProvider, get_in_memory_push_outbox
from apps.notifications.retry import execute_with_jittered_retry
from apps.notifications.services import (
    dispatch_cancellation_notifications,
    dispatch_wave_notifications,
)
from apps.notifications.sms import (
    AfricasTalkingSMSProvider,
    OrangeCameroonSMSProvider,
    TwilioSMSProvider,
    get_in_memory_sms_outbox,
)
from apps.notifications.tasks import enqueue_wave_notifications
from apps.notifications.templates import (
    SMS_MAX_CHARS,
    is_gsm7,
    render_cancellation_sms,
    render_urgent_alert_sms,
    sanitize_gsm7,
)
from apps.requests.models import BloodRequest, RequestSource, RequestStatus, RequestUrgency

pytestmark = pytest.mark.django_db


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mint_access_token(user)}")
    return client


def _make_world():
    city = City.objects.create(
        slug="yaounde-notif-test",
        name_fr="Yaoundé",
        name_en="Yaounde",
        timezone="Africa/Douala",
        center_point=Point(11.5117, 3.8689, srid=4326),
        is_active=True,
    )
    hospital = Hospital.objects.create(
        city=city,
        name="Hôpital Gynéco-Obstétrique et Pédiatrique de Yaoundé",
        facility_type=FacilityType.HOSPITAL,
        status=HospitalStatus.VERIFIED,
        address_text="Ngousso, Yaoundé",
        location=Point(11.5117, 3.8689, srid=4326),
    )
    return city, hospital


def _make_donor(
    city: City,
    *,
    phone: str,
    locale: str = LocaleChoice.FR,
    push_opt_in: bool = False,
    sms_opt_in: bool = True,
) -> User:
    user = User.objects.create_donor(phone=phone, display_name="Donor", preferred_locale=locale)
    now = datetime.now(tz=UTC)
    DonorProfile.objects.create(
        user=user,
        city=city,
        blood_group=BloodGroup.O_POS,
        is_available=True,
        location_home=Point(11.515, 3.870, srid=4326),
        location_updated_at=now,
        push_opt_in=push_opt_in,
        sms_opt_in=sms_opt_in,
        consent_version="v1",
        consented_at=now,
    )
    return user


def _make_request(city: City, hospital: Hospital, *, urgency: str = RequestUrgency.URGENT):
    now = datetime.now(tz=UTC)
    return BloodRequest.objects.create(
        city=city,
        hospital=hospital,
        source=RequestSource.HOSPITAL,
        status=RequestStatus.ACTIVE,
        urgency=urgency,
        blood_group_needed="O+",
        units_needed=1,
        target_pledge_count=2,
        ward_bed_ref="SECRET-WARD-99",
        notes_public="CONFIDENTIAL-PATIENT-NOTE",
        next_wave_at=now,
        expires_at=now + timedelta(hours=24),
    )


def test_gsm7_templates_bilingual_bounded_and_zero_patient_pii():
    long_hosp = (
        "Centre Hospitalier Universitaire Très Spécialisé — "
        "Maternité & Hématologie d’Essos (Cœur de Yaoundé)"
    )
    for locale in ("fr", "en"):
        sms = render_urgent_alert_sms(
            locale=locale,
            urgency="CRITICAL",
            blood_group="O+",
            hospital_name=long_hosp,
            city_name="Yaoundé",
            distance_band="< 5 km",
            alert_url="https://metsie-maya.cm/donor/alerts",
        )
        assert len(sms) <= SMS_MAX_CHARS
        assert is_gsm7(sms), f"Non-GSM7 chars in: {sms!r}"
        assert "O+" in sms
        assert "SECRET-WARD" not in sms
        assert "PATIENT" not in sms

        cancel_sms = render_cancellation_sms(
            locale=locale,
            blood_group="O+",
            hospital_name=long_hosp,
            closed_status="FULFILLED",
        )
        assert len(cancel_sms) <= SMS_MAX_CHARS
        assert is_gsm7(cancel_sms), f"Non-GSM7 chars in: {cancel_sms!r}"
        assert "O+" in cancel_sms

    assert sanitize_gsm7("Cœur d’hôpital — «test»") == 'Coeur d\'hopital - "test"'


def test_execute_with_jittered_retry_behavior():
    sleeps: list[float] = []
    attempts = 0

    def _flaky():
        nonlocal attempts
        attempts += 1
        return {"ok": attempts >= 3, "retryable": attempts < 3}

    res = execute_with_jittered_retry(
        _flaky,
        max_attempts=3,
        base_delay_seconds=0.1,
        max_delay_seconds=0.5,
        should_retry_result=lambda r: r["retryable"],
        sleep_fn=sleeps.append,
    )
    assert res["ok"] is True
    assert attempts == 3
    assert len(sleeps) == 2

    # Non-retryable result returns immediately without sleeping.
    sleeps.clear()
    calls = 0

    def _perm_fail():
        nonlocal calls
        calls += 1
        return {"ok": False, "retryable": False}

    res2 = execute_with_jittered_retry(
        _perm_fail,
        max_attempts=3,
        should_retry_result=lambda r: r["retryable"],
        sleep_fn=sleeps.append,
    )
    assert res2["ok"] is False
    assert calls == 1
    assert sleeps == []


def test_push_subscription_crud_encryption_and_erasure():
    city, _hospital = _make_world()
    d1 = _make_donor(city, phone="+237679000001")
    d2 = _make_donor(city, phone="+237679000002")

    # Reject non-HTTPS endpoint in non-DEBUG mode.
    r_bad = _auth_client(d1).post(
        "/api/v1/donor/push-subscriptions/",
        {
            "endpoint": "http://insecure.example/push/1",
            "p256dh": "key-p256dh",
            "auth": "key-auth",
        },
        format="json",
    )
    assert r_bad.status_code == 400

    endpoint = "https://fcm.googleapis.com/fcm/send/device-abc-123"
    r_create = _auth_client(d1).post(
        "/api/v1/donor/push-subscriptions/",
        {
            "endpoint": endpoint,
            "p256dh": "super-secret-p256dh",
            "auth": "super-secret-auth",
            "user_agent_short": "Chrome Android",
        },
        format="json",
    )
    assert r_create.status_code == 201
    sub_id = r_create.data["id"]
    assert "fcm.googleapis.com" not in str(r_create.data)
    assert "super-secret" not in str(r_create.data)

    db_sub = PushSubscription.objects.get(id=sub_id)
    assert db_sub.endpoint_hash == hash_token_sha256(endpoint)
    assert endpoint not in db_sub.endpoint_enc
    assert "super-secret" not in db_sub.p256dh_enc
    assert db_sub.to_subscription_info() == {
        "endpoint": endpoint,
        "keys": {"p256dh": "super-secret-p256dh", "auth": "super-secret-auth"},
    }
    assert DonorProfile.objects.get(user=d1).push_opt_in is True

    # List endpoint omits secrets.
    r_list = _auth_client(d1).get("/api/v1/donor/push-subscriptions/")
    assert r_list.status_code == 200
    assert len(r_list.data["results"]) == 1
    assert "endpoint" not in str(r_list.data)

    # Cross-user deletion returns 404.
    assert _auth_client(d2).delete(f"/api/v1/donor/push-subscriptions/{sub_id}/").status_code == 404

    # Owner deletes last subscription -> push_opt_in resets to False.
    assert _auth_client(d1).delete(f"/api/v1/donor/push-subscriptions/{sub_id}/").status_code == 204
    assert DonorProfile.objects.get(user=d1).push_opt_in is False

    # Erasure receiver hard-deletes subscriptions.
    _auth_client(d2).post(
        "/api/v1/donor/push-subscriptions/",
        {
            "endpoint": "https://fcm.googleapis.com/fcm/send/erase-me",
            "p256dh": "p256dh-val",
            "auth": "auth-val",
        },
        format="json",
    )
    assert PushSubscription.objects.filter(user=d2).count() == 1
    assert _auth_client(d2).delete("/api/v1/donor/me/").status_code == 204
    assert PushSubscription.objects.filter(user=d2).count() == 0


def test_wave_and_cancellation_delivery_push_first_sms_fallback_and_410_prune(
    django_capture_on_commit_callbacks,
):
    push_outbox = get_in_memory_push_outbox()
    sms_outbox = get_in_memory_sms_outbox()
    push_outbox.clear()
    sms_outbox.clear()

    city, hospital = _make_world()
    # 1. Push OK on URGENT -> Push only, SMS skipped.
    d_push_ok = _make_donor(city, phone="+237670100001", locale="fr", push_opt_in=True)
    # 2. Push 410 Gone -> prunes dead subscription and falls back to SMS.
    d_push_gone = _make_donor(city, phone="+237670100002", locale="en", push_opt_in=True)
    # 3. No push subscription -> SMS directly.
    d_sms_only = _make_donor(city, phone="+237670100003", locale="fr", push_opt_in=False)

    sub_ok_ep = "https://push.example/ok-1"
    sub_gone_ep = "https://push.example/gone-410"
    _auth_client(d_push_ok).post(
        "/api/v1/donor/push-subscriptions/",
        {"endpoint": sub_ok_ep, "p256dh": "p1", "auth": "a1"},
        format="json",
    )
    _auth_client(d_push_gone).post(
        "/api/v1/donor/push-subscriptions/",
        {"endpoint": sub_gone_ep, "p256dh": "p2", "auth": "a2"},
        format="json",
    )
    push_outbox.endpoint_status_overrides[sub_gone_ep] = 410

    req = _make_request(city, hospital, urgency=RequestUrgency.URGENT)
    with django_capture_on_commit_callbacks(execute=True):
        wave = execute_alert_wave(req.id, wave_number=1)
    assert wave is not None and wave.status == WaveStatus.COMPLETED
    assert ProcrastinateJob.objects.filter(queueing_lock=f"notify_wave:{wave.id}:0").exists()
    # Coalescing duplicate enqueue returns empty list.
    alert_ids = list(DonationAlert.objects.filter(request=req).values_list("id", flat=True))
    assert enqueue_wave_notifications(request_id=req.id, wave_id=wave.id, alert_ids=alert_ids) == []

    stats = dispatch_wave_notifications(alert_ids)
    assert stats["processed"] == 3
    assert stats["push_sent"] == 1
    assert stats["push_failed"] == 1
    assert stats["push_pruned"] == 1
    assert stats["sms_sent"] == 2
    assert stats["sms_failed"] == 0

    # Dead 410 subscription removed from DB.
    assert not PushSubscription.objects.filter(user=d_push_gone).exists()
    assert PushSubscription.objects.filter(user=d_push_ok).exists()

    alerts = {a.donor_id: a for a in DonationAlert.objects.filter(request=req)}
    assert alerts[d_push_ok.id].push_status == DeliveryStatus.SENT
    assert alerts[d_push_ok.id].sms_status == DeliveryStatus.SKIPPED
    assert alerts[d_push_ok.id].primary_channel == AlertChannel.PUSH

    assert alerts[d_push_gone.id].push_status == DeliveryStatus.FAILED
    assert alerts[d_push_gone.id].sms_status == DeliveryStatus.SENT
    assert alerts[d_push_gone.id].primary_channel == AlertChannel.SMS

    assert alerts[d_sms_only.id].sms_status == DeliveryStatus.SENT
    assert alerts[d_sms_only.id].primary_channel == AlertChannel.SMS

    # Verify GSM-7 SMS bodies & zero confidential notes/ward leakage.
    assert len(sms_outbox.messages) == 2
    for msg in sms_outbox.messages:
        assert len(msg["body"]) <= SMS_MAX_CHARS
        assert is_gsm7(msg["body"])
        assert "SECRET-WARD" not in msg["body"]
        assert "CONFIDENTIAL-PATIENT" not in msg["body"]

    # Cancellation notices: mark sub_ok gone to verify pruning during cancel too.
    push_outbox.clear()
    sms_outbox.clear()
    push_outbox.endpoint_status_overrides[sub_ok_ep] = 404
    with django_capture_on_commit_callbacks(execute=True):
        dispatch_cancellation_alerts(req.id, closed_status=RequestStatus.FULFILLED)
    assert ProcrastinateJob.objects.filter(queueing_lock=f"notify_cancel:{req.id}:0").exists()

    c_stats = dispatch_cancellation_notifications(alert_ids, closed_status=RequestStatus.FULFILLED)
    assert c_stats["processed"] == 3
    assert c_stats["push_pruned"] == 1
    assert c_stats["sms_sent"] == 3
    assert not PushSubscription.objects.filter(user=d_push_ok).exists()


def test_critical_urgency_sends_both_push_and_sms():
    push_outbox = get_in_memory_push_outbox()
    sms_outbox = get_in_memory_sms_outbox()
    push_outbox.clear()
    sms_outbox.clear()

    city, hospital = _make_world()
    donor = _make_donor(
        city,
        phone="+237670200001",
        locale="en",
        push_opt_in=True,
        sms_opt_in=True,
    )
    _auth_client(donor).post(
        "/api/v1/donor/push-subscriptions/",
        {"endpoint": "https://push.example/crit-1", "p256dh": "p", "auth": "a"},
        format="json",
    )
    req = _make_request(city, hospital, urgency=RequestUrgency.CRITICAL)
    wave = AlertWave.objects.create(
        request=req,
        wave_number=1,
        radius_km=5,
        match_mode=MatchMode.ISOGROUP,
        status=WaveStatus.COMPLETED,
    )
    alert = DonationAlert.objects.create(
        request=req,
        wave=wave,
        donor=donor,
        distance_band="< 2 km",
        primary_channel=AlertChannel.PUSH,
        push_status=DeliveryStatus.PENDING,
        sms_status=DeliveryStatus.PENDING,
    )

    stats = dispatch_wave_notifications([alert.id])
    assert stats["push_sent"] == 1
    assert stats["sms_sent"] == 1
    alert.refresh_from_db()
    assert alert.push_status == DeliveryStatus.SENT
    assert alert.sms_status == DeliveryStatus.SENT


def test_production_http_sms_and_vapid_adapters_with_retries():
    sleeps: list[float] = []

    # 1. Africa's Talking retries 503 then succeeds.
    at_calls = 0

    def _at_handler(request: httpx.Request) -> httpx.Response:
        nonlocal at_calls
        at_calls += 1
        assert request.headers["apiKey"] == "at-key"
        if at_calls == 1:
            return httpx.Response(503, json={"error": "temp"})
        return httpx.Response(
            201,
            json={"SMSMessageData": {"Recipients": [{"messageId": "ATX-1", "statusCode": 101}]}},
        )

    at = AfricasTalkingSMSProvider(
        username="sandbox",
        api_key="at-key",
        sandbox=True,
        client=httpx.Client(transport=httpx.MockTransport(_at_handler)),
        max_attempts=2,
        sleep_fn=sleeps.append,
    )
    res_at = at.send_sms(to_e164="+237670000111", body="Test", idempotency_key="k1")
    assert res_at.delivered is True and res_at.message_id == "ATX-1" and at_calls == 2

    # 2. Twilio 201 Created.
    def _tw_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/Accounts/AC123/Messages.json")
        return httpx.Response(201, json={"sid": "SM999"})

    tw = TwilioSMSProvider(
        account_sid="AC123",
        auth_token="tok",
        from_number="+15005550006",
        client=httpx.Client(transport=httpx.MockTransport(_tw_handler)),
        max_attempts=2,
        sleep_fn=sleeps.append,
    )
    res_tw = tw.send_sms(to_e164="+237670000222", body="Test", idempotency_key="k2")
    assert res_tw.delivered is True and res_tw.message_id == "SM999"

    # 3. Orange Cameroun fetches OAuth2 token once and sends SMS.
    orange_token_calls = 0

    def _or_handler(request: httpx.Request) -> httpx.Response:
        nonlocal orange_token_calls
        if "oauth/v3/token" in str(request.url):
            orange_token_calls += 1
            return httpx.Response(200, json={"access_token": "org-tok", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer org-tok"
        return httpx.Response(
            201,
            json={"outboundSMSMessageRequest": {"resourceURL": "res/123"}},
        )

    orange = OrangeCameroonSMSProvider(
        client_id="cid",
        client_secret="csec",
        sender_address="tel:+237000000000",
        client=httpx.Client(transport=httpx.MockTransport(_or_handler)),
        max_attempts=2,
        sleep_fn=sleeps.append,
    )
    r1 = orange.send_sms(to_e164="+237670000333", body="Test1", idempotency_key="k3")
    r2 = orange.send_sms(to_e164="+237670000333", body="Test2", idempotency_key="k4")
    assert r1.delivered is True and r2.delivered is True and orange_token_calls == 1

    # 4. VapidWebPushProvider classifies 410 Gone without retrying and retries 503.
    def _gone_webpush(**kwargs):
        raise WebPushException("Gone", response=SimpleNamespace(status_code=410))

    vp_gone = VapidWebPushProvider(
        vapid_private_key="priv",
        vapid_admin_email="mailto:ops@metsie-maya.cm",
        webpush_fn=_gone_webpush,
        max_attempts=3,
        sleep_fn=sleeps.append,
    )
    sleeps.clear()
    res_gone = vp_gone.send_push(
        subscription_info={"endpoint": "https://push.example/1", "keys": {}},
        payload={"title": "Urgent"},
    )
    assert res_gone.delivered is False and res_gone.gone is True and sleeps == []

    wp_calls = 0

    def _flaky_webpush(**kwargs):
        nonlocal wp_calls
        wp_calls += 1
        assert "timeout" in kwargs
        if wp_calls == 1:
            raise WebPushException("Temp", response=SimpleNamespace(status_code=503))
        return SimpleNamespace(status_code=201)

    vp_ok = VapidWebPushProvider(
        vapid_private_key="priv",
        vapid_admin_email="mailto:ops@metsie-maya.cm",
        webpush_fn=_flaky_webpush,
        max_attempts=2,
        sleep_fn=sleeps.append,
    )
    res_ok = vp_ok.send_push(
        subscription_info={"endpoint": "https://push.example/2", "keys": {}},
        payload={"title": "Urgent"},
    )
    assert res_ok.delivered is True and wp_calls == 2
