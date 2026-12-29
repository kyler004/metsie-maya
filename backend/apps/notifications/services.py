"""Notification orchestration, Push-first + SMS fallback routing, and push subscription CRUD."""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import record_audit_event
from apps.core.crypto import encrypt_value, hash_token_sha256
from apps.core.db import BULK_CHUNK_SIZE, iter_chunks
from apps.core.ratelimit import enforce_rate_limit
from apps.donors.models import DonorProfile
from apps.matching.models import (
    AlertChannel,
    AlertResponse,
    DeliveryStatus,
    DonationAlert,
)
from apps.notifications.models import (
    AAD_AUTH,
    AAD_ENDPOINT,
    AAD_P256DH,
    PushSubscription,
)
from apps.notifications.push import get_push_provider
from apps.notifications.sms import get_sms_provider
from apps.notifications.templates import (
    render_cancellation_push_payload,
    render_cancellation_sms,
    render_urgent_alert_push_payload,
    render_urgent_alert_sms,
)
from apps.requests.models import RequestUrgency

logger = logging.getLogger(__name__)

MAX_PUSH_SUBSCRIPTIONS_PER_USER = 10


def _validate_push_endpoint(endpoint: str) -> str:
    cleaned = endpoint.strip()
    if cleaned.startswith("https://"):
        return cleaned
    if settings.DEBUG and (
        cleaned.startswith("http://localhost") or cleaned.startswith("http://127.0.0.1")
    ):
        return cleaned
    raise ValidationError({"endpoint": "Push subscription endpoint must use HTTPS."})


def register_push_subscription(
    user,
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    user_agent_short: str = "",
    ip_hash: str = "",
) -> PushSubscription:
    """Create or update an encrypted Web Push subscription and enable donor push_opt_in."""
    enforce_rate_limit(f"push_sub:user:{user.id}", limit=20, window_seconds=3600)
    valid_endpoint = _validate_push_endpoint(endpoint)
    p256dh_clean = p256dh.strip()
    auth_clean = auth.strip()
    if not p256dh_clean or not auth_clean:
        raise ValidationError("Push subscription keys p256dh and auth are required.")

    endpoint_hash = hash_token_sha256(valid_endpoint)
    ua_clean = user_agent_short.strip()[:120]

    with transaction.atomic():
        sub, _created = PushSubscription.objects.update_or_create(
            endpoint_hash=endpoint_hash,
            defaults={
                "user": user,
                "endpoint_enc": encrypt_value(valid_endpoint, aad=AAD_ENDPOINT),
                "p256dh_enc": encrypt_value(p256dh_clean, aad=AAD_P256DH),
                "auth_enc": encrypt_value(auth_clean, aad=AAD_AUTH),
                "user_agent_short": ua_clean,
            },
        )
        # Keep at most MAX_PUSH_SUBSCRIPTIONS_PER_USER devices per donor.
        stale_ids = list(
            PushSubscription.objects.filter(user=user)
            .order_by("-updated_at", "-id")
            .values_list("id", flat=True)[MAX_PUSH_SUBSCRIPTIONS_PER_USER:]
        )
        if stale_ids:
            PushSubscription.objects.filter(id__in=stale_ids).delete()

        DonorProfile.objects.filter(user=user).update(push_opt_in=True)
        record_audit_event(
            action="donor.push_subscription.registered",
            actor=user,
            target_type="push_subscription",
            target_id=str(sub.id),
            metadata={"channel": "push", "outcome": "registered"},
            ip_hash=ip_hash,
        )
    return sub


def delete_push_subscription(
    user,
    subscription_id: uuid.UUID,
    *,
    ip_hash: str = "",
) -> None:
    """Delete a donor-owned push subscription and sync push_opt_in when none remain."""
    with transaction.atomic():
        sub = PushSubscription.objects.filter(id=subscription_id, user=user).first()
        if sub is None:
            raise NotFound("Push subscription not found.")
        sub_id_str = str(sub.id)
        sub.delete()
        if not PushSubscription.objects.filter(user=user).exists():
            DonorProfile.objects.filter(user=user).update(push_opt_in=False)
        record_audit_event(
            action="donor.push_subscription.deleted",
            actor=user,
            target_type="push_subscription",
            target_id=sub_id_str,
            metadata={"channel": "push", "outcome": "deleted"},
            ip_hash=ip_hash,
        )


def _alert_click_url() -> str:
    return f"{settings.PUBLIC_APP_URL}/donor/alerts"


def _load_subscriptions_by_user(
    user_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[PushSubscription]]:
    grouped: dict[uuid.UUID, list[PushSubscription]] = defaultdict(list)
    for sub in PushSubscription.objects.filter(user_id__in=user_ids).order_by("-updated_at"):
        grouped[sub.user_id].append(sub)
    return grouped


def dispatch_wave_notifications(
    alert_ids: list[uuid.UUID],
    *,
    batch_size: int = BULK_CHUNK_SIZE,
) -> dict[str, int]:
    """Deliver urgent wave alerts using Push-first + SMS fallback outside DB transactions."""
    push_provider = get_push_provider()
    sms_provider = get_sms_provider()
    click_url = _alert_click_url()

    counts = {
        "processed": 0,
        "push_sent": 0,
        "push_failed": 0,
        "push_pruned": 0,
        "sms_sent": 0,
        "sms_failed": 0,
    }

    for id_chunk in iter_chunks(alert_ids, size=batch_size):
        # 1. Read chunk snapshot strictly outside any write transaction.
        alerts = list(
            DonationAlert.objects.select_related(
                "request",
                "request__hospital",
                "request__city",
                "donor",
            )
            .filter(
                id__in=id_chunk,
                response_status=AlertResponse.PENDING,
                cancellation_sent_at__isnull=True,
            )
            .order_by("id")
        )
        if not alerts:
            continue

        donor_ids = list({a.donor_id for a in alerts})
        profiles_by_user = {
            p.user_id: p
            for p in DonorProfile.objects.filter(user_id__in=donor_ids).only(
                "user_id", "push_opt_in", "sms_opt_in"
            )
        }
        subs_by_user = _load_subscriptions_by_user(donor_ids)

        gone_sub_ids: set[uuid.UUID] = set()
        alerts_to_update: list[DonationAlert] = []

        # 2. Perform all outbound Push/SMS HTTP calls outside any DB transaction.
        for alert in alerts:
            counts["processed"] += 1
            donor = alert.donor
            req = alert.request
            profile = profiles_by_user.get(donor.id)
            push_opt_in = bool(profile.push_opt_in) if profile is not None else False
            sms_opt_in = bool(profile.sms_opt_in) if profile is not None else False
            locale = donor.preferred_locale or "fr"
            city_name = req.city.name_en if locale == "en" else req.city.name_fr
            donor_subs = subs_by_user.get(donor.id, [])

            new_push_status = alert.push_status
            new_sms_status = alert.sms_status
            new_primary = alert.primary_channel

            push_delivered = False
            if push_opt_in and donor_subs and alert.push_status == DeliveryStatus.PENDING:
                payload = render_urgent_alert_push_payload(
                    locale=locale,
                    alert_id=str(alert.id),
                    request_id=str(req.id),
                    urgency=req.urgency,
                    blood_group=req.blood_group_needed,
                    hospital_name=req.hospital.name,
                    city_name=city_name,
                    distance_band=alert.distance_band,
                    click_url=click_url,
                )
                for sub in donor_subs:
                    try:
                        sub_info = sub.to_subscription_info()
                    except Exception:
                        gone_sub_ids.add(sub.id)
                        continue
                    res = push_provider.send_push(
                        subscription_info=sub_info,
                        payload=payload,
                        ttl_seconds=3600,
                    )
                    if res.delivered:
                        push_delivered = True
                    elif res.gone:
                        gone_sub_ids.add(sub.id)

                if push_delivered:
                    new_push_status = DeliveryStatus.SENT
                    new_primary = AlertChannel.PUSH
                    counts["push_sent"] += 1
                else:
                    new_push_status = DeliveryStatus.FAILED
                    counts["push_failed"] += 1
            elif alert.push_status == DeliveryStatus.PENDING:
                new_push_status = DeliveryStatus.SKIPPED

            # SMS fallback: send if push did not deliver OR urgency is CRITICAL with sms_opt_in.
            should_send_sms = sms_opt_in and (
                not push_delivered or req.urgency == RequestUrgency.CRITICAL
            )
            if should_send_sms and alert.sms_status in (
                DeliveryStatus.PENDING,
                DeliveryStatus.SKIPPED,
            ):
                phone = donor.get_phone()
                if phone:
                    sms_body = render_urgent_alert_sms(
                        locale=locale,
                        urgency=req.urgency,
                        blood_group=req.blood_group_needed,
                        hospital_name=req.hospital.name,
                        city_name=city_name,
                        distance_band=alert.distance_band,
                        alert_url=click_url,
                    )
                    sms_res = sms_provider.send_sms(
                        to_e164=phone,
                        body=sms_body,
                        idempotency_key=f"alert:{alert.id}",
                    )
                    if sms_res.delivered:
                        new_sms_status = DeliveryStatus.SENT
                        if not push_delivered:
                            new_primary = AlertChannel.SMS
                        counts["sms_sent"] += 1
                    else:
                        new_sms_status = DeliveryStatus.FAILED
                        counts["sms_failed"] += 1
                else:
                    new_sms_status = DeliveryStatus.SKIPPED
            elif push_delivered and req.urgency != RequestUrgency.CRITICAL:
                new_sms_status = DeliveryStatus.SKIPPED

            if (
                new_push_status != alert.push_status
                or new_sms_status != alert.sms_status
                or new_primary != alert.primary_channel
            ):
                alert.push_status = new_push_status
                alert.sms_status = new_sms_status
                alert.primary_channel = new_primary
                alerts_to_update.append(alert)

        # 3. Persist status updates and prune 404/410 subscriptions in one short transaction.
        if gone_sub_ids or alerts_to_update:
            with transaction.atomic():
                if gone_sub_ids:
                    deleted, _ = PushSubscription.objects.filter(id__in=gone_sub_ids).delete()
                    counts["push_pruned"] += deleted
                if alerts_to_update:
                    DonationAlert.objects.bulk_update(
                        alerts_to_update,
                        ["push_status", "sms_status", "primary_channel"],
                        batch_size=batch_size,
                    )

    logger.info("wave_notifications_dispatched", extra={"counts": counts})
    return counts


def dispatch_cancellation_notifications(
    alert_ids: list[uuid.UUID],
    *,
    closed_status: str,
    batch_size: int = BULK_CHUNK_SIZE,
) -> dict[str, int]:
    """Send bilingual cancellation notices via Push/SMS outside DB transactions."""
    push_provider = get_push_provider()
    sms_provider = get_sms_provider()
    click_url = _alert_click_url()

    counts = {
        "processed": 0,
        "push_sent": 0,
        "push_pruned": 0,
        "sms_sent": 0,
    }

    for id_chunk in iter_chunks(alert_ids, size=batch_size):
        alerts = list(
            DonationAlert.objects.select_related(
                "request",
                "request__hospital",
                "donor",
            )
            .filter(id__in=id_chunk)
            .order_by("id")
        )
        if not alerts:
            continue

        donor_ids = list({a.donor_id for a in alerts})
        profiles_by_user = {
            p.user_id: p
            for p in DonorProfile.objects.filter(user_id__in=donor_ids).only(
                "user_id", "push_opt_in", "sms_opt_in"
            )
        }
        subs_by_user = _load_subscriptions_by_user(donor_ids)
        gone_sub_ids: set[uuid.UUID] = set()

        for alert in alerts:
            counts["processed"] += 1
            donor = alert.donor
            req = alert.request
            profile = profiles_by_user.get(donor.id)
            push_opt_in = bool(profile.push_opt_in) if profile is not None else False
            sms_opt_in = bool(profile.sms_opt_in) if profile is not None else False
            locale = donor.preferred_locale or "fr"
            donor_subs = subs_by_user.get(donor.id, [])

            push_delivered = False
            if push_opt_in and donor_subs:
                payload = render_cancellation_push_payload(
                    locale=locale,
                    alert_id=str(alert.id),
                    request_id=str(req.id),
                    blood_group=req.blood_group_needed,
                    hospital_name=req.hospital.name,
                    closed_status=closed_status,
                    click_url=click_url,
                )
                for sub in donor_subs:
                    try:
                        sub_info = sub.to_subscription_info()
                    except Exception:
                        gone_sub_ids.add(sub.id)
                        continue
                    res = push_provider.send_push(
                        subscription_info=sub_info,
                        payload=payload,
                        ttl_seconds=1800,
                    )
                    if res.delivered:
                        push_delivered = True
                    elif res.gone:
                        gone_sub_ids.add(sub.id)
                if push_delivered:
                    counts["push_sent"] += 1

            # Notify via SMS if donor previously received an SMS alert or has no active push.
            should_sms = (alert.sms_status == DeliveryStatus.SENT) or (
                sms_opt_in and not push_delivered
            )
            if should_sms:
                phone = donor.get_phone()
                if phone:
                    sms_body = render_cancellation_sms(
                        locale=locale,
                        blood_group=req.blood_group_needed,
                        hospital_name=req.hospital.name,
                        closed_status=closed_status,
                    )
                    sms_res = sms_provider.send_sms(
                        to_e164=phone,
                        body=sms_body,
                        idempotency_key=f"cancel:{alert.id}",
                    )
                    if sms_res.delivered:
                        counts["sms_sent"] += 1

        if gone_sub_ids:
            with transaction.atomic():
                deleted, _ = PushSubscription.objects.filter(id__in=gone_sub_ids).delete()
                counts["push_pruned"] += deleted

    logger.info("cancellation_notifications_dispatched", extra={"counts": counts})
    return counts
