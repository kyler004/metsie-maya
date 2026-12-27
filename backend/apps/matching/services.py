"""Domain services for expanding wave execution, cancellations, maintenance, and donor alerts."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from django.db import connection, transaction
from psycopg import sql as pg_sql
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound

from apps.core.audit import record_audit_event
from apps.core.db import BULK_CHUNK_SIZE, iter_chunks
from apps.donors.eligibility import local_today
from apps.donors.geo import distance_band_km
from apps.donors.models import DonorProfile
from apps.matching.compatibility import (
    candidate_cap_for_wave,
    eligible_blood_groups,
    wave_plan_for_city,
)
from apps.matching.models import (
    AlertChannel,
    AlertResponse,
    AlertWave,
    DeliveryStatus,
    DonationAlert,
    WaveStatus,
)
from apps.matching.queries import CandidateMatch, find_wave_candidates
from apps.matching.signals import request_cancellations_ready, wave_alerts_created
from apps.matching.tasks import enqueue_wave_job
from apps.requests.models import (
    OPEN_REQUEST_STATUSES,
    BloodRequest,
    DonorPledge,
    PledgeStatus,
    RequestStatus,
)
from apps.requests.services import PledgeCreatedResult, create_donor_pledge
from apps.requests.signals import request_activated, request_closed

logger = logging.getLogger(__name__)

STALE_WAVE_MINUTES = 5


class AlertConflictError(APIException):
    """Raised when a donor tries to respond to an already-handled or cancelled alert."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "alert_conflict"
    default_detail = "Alert cannot be updated in its current state."


def _resolve_channel_defaults(*, push_opt_in: bool, sms_opt_in: bool) -> tuple[str, str, str]:
    if push_opt_in:
        return (
            AlertChannel.PUSH,
            DeliveryStatus.PENDING,
            DeliveryStatus.PENDING if sms_opt_in else DeliveryStatus.SKIPPED,
        )
    if sms_opt_in:
        return (
            AlertChannel.SMS,
            DeliveryStatus.SKIPPED,
            DeliveryStatus.PENDING,
        )
    return (
        AlertChannel.IN_APP,
        DeliveryStatus.SKIPPED,
        DeliveryStatus.SKIPPED,
    )


def _insert_alert_chunk(
    *,
    request_id: uuid.UUID,
    wave_id: uuid.UUID,
    chunk: list[CandidateMatch],
    now: datetime,
    today,
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Insert up to BULK_CHUNK_SIZE alerts idempotently and increment daily_alert_count."""
    donor_ids = [match.user_id for match in chunk]
    prefs = {
        uid: (bool(push), bool(sms))
        for uid, push, sms in DonorProfile.objects.filter(user_id__in=donor_ids).values_list(
            "user_id",
            "push_opt_in",
            "sms_opt_in",
        )
    }

    params: list[object] = []
    for match in chunk:
        push_opt, sms_opt = prefs.get(match.user_id, (False, False))
        primary, push_st, sms_st = _resolve_channel_defaults(
            push_opt_in=push_opt,
            sms_opt_in=sms_opt,
        )
        params.extend(
            [
                str(uuid.uuid4()),
                str(request_id),
                str(wave_id),
                str(match.user_id),
                distance_band_km(match.distance_meters),
                primary,
                push_st,
                sms_st,
                AlertResponse.PENDING,
                now,
                now,
            ]
        )

    row_ph = pg_sql.SQL("(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)")
    insert_sql = pg_sql.SQL(
        "INSERT INTO donation_alerts ("
        "id, request_id, wave_id, donor_id, distance_band, "
        "primary_channel, push_status, sms_status, response_status, sent_at, created_at"
        ") VALUES {rows} "
        "ON CONFLICT (request_id, donor_id) DO NOTHING "
        "RETURNING id, donor_id;"
    ).format(rows=pg_sql.SQL(", ").join([row_ph] * len(chunk)))

    inserted_alert_ids: list[uuid.UUID] = []
    inserted_donor_ids: list[uuid.UUID] = []
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(insert_sql, params)
            rows = cursor.fetchall()
            for alert_id_raw, donor_id_raw in rows:
                inserted_alert_ids.append(
                    alert_id_raw
                    if isinstance(alert_id_raw, uuid.UUID)
                    else uuid.UUID(str(alert_id_raw))
                )
                inserted_donor_ids.append(
                    donor_id_raw
                    if isinstance(donor_id_raw, uuid.UUID)
                    else uuid.UUID(str(donor_id_raw))
                )

            if inserted_donor_ids:
                cursor.execute(
                    """
                    UPDATE donor_profiles
                    SET daily_alert_count = CASE
                            WHEN daily_alert_window_date IS NULL
                                 OR daily_alert_window_date < %s
                            THEN 1
                            ELSE daily_alert_count + 1
                        END,
                        daily_alert_window_date = %s,
                        last_alerted_at = %s,
                        updated_at = %s
                    WHERE user_id = ANY(%s::uuid[]);
                    """,
                    [today, today, now, now, [str(uid) for uid in inserted_donor_ids]],
                )

    return inserted_alert_ids, inserted_donor_ids


def execute_alert_wave(
    request_id: uuid.UUID,
    *,
    wave_number: int,
    allow_rerun: bool = False,
    now: datetime | None = None,
) -> AlertWave | None:
    """Execute an expanding geographic wave purely inside PostGIS with chunked alert writes."""
    current = now or datetime.now(tz=UTC)
    wave_id: uuid.UUID | None = None

    with transaction.atomic():
        req = (
            BloodRequest.objects.select_for_update(of=("self",))
            .select_related("city", "hospital")
            .filter(id=request_id)
            .first()
        )
        if req is None:
            return None

        plan = wave_plan_for_city(
            req.city,
            require_isogroup_only=req.require_isogroup_only,
        )
        if wave_number < 1 or wave_number > len(plan):
            return None
        _num, radius_km, match_mode = plan[wave_number - 1]

        wave, _created = AlertWave.objects.select_for_update().get_or_create(
            request=req,
            wave_number=wave_number,
            defaults={
                "radius_km": radius_km,
                "match_mode": match_mode,
                "status": WaveStatus.QUEUED,
            },
        )

        eligible_to_run = (
            req.status == RequestStatus.ACTIVE
            and req.expires_at > current
            and req.active_pledge_count < req.target_pledge_count
        )
        if not eligible_to_run:
            if wave.status == WaveStatus.QUEUED:
                wave.radius_km = radius_km
                wave.match_mode = match_mode
                wave.status = WaveStatus.SKIPPED
                wave.finished_at = current
                wave.save(
                    update_fields=[
                        "radius_km",
                        "match_mode",
                        "status",
                        "finished_at",
                        "updated_at",
                    ]
                )
            return wave

        if wave.status == WaveStatus.RUNNING:
            return wave
        if wave.status == WaveStatus.COMPLETED and not allow_rerun:
            return wave

        wave.radius_km = radius_km
        wave.match_mode = match_mode
        wave.status = WaveStatus.RUNNING
        wave.started_at = current
        wave.finished_at = None
        wave.error_summary = ""
        wave.save(
            update_fields=[
                "radius_km",
                "match_mode",
                "status",
                "started_at",
                "finished_at",
                "error_summary",
                "updated_at",
            ]
        )

        wave_id = wave.id
        city_id = req.city_id
        hospital_point = req.hospital.location
        blood_group_needed = req.blood_group_needed
        require_isogroup_only = req.require_isogroup_only
        target_pledge_count = req.target_pledge_count
        daily_alert_cap = req.city.daily_alert_cap
        wave_interval_minutes = req.city.wave_interval_minutes
        total_waves = len(plan)
        today = local_today(req.city)

    assert wave_id is not None

    try:
        groups = eligible_blood_groups(
            blood_group_needed,
            match_mode=match_mode,
            require_isogroup_only=require_isogroup_only,
        )
        limit = candidate_cap_for_wave(wave_number, target_pledge_count)
        candidates = find_wave_candidates(
            request_id=request_id,
            city_id=city_id,
            hospital_point=hospital_point,
            blood_groups=groups,
            radius_km=radius_km,
            today=today,
            daily_alert_cap=daily_alert_cap,
            limit=limit,
        )

        inserted_alert_ids: list[uuid.UUID] = []
        for chunk in iter_chunks(candidates, size=BULK_CHUNK_SIZE):
            new_alerts, _new_donors = _insert_alert_chunk(
                request_id=request_id,
                wave_id=wave_id,
                chunk=chunk,
                now=current,
                today=today,
            )
            inserted_alert_ids.extend(new_alerts)
    except Exception as exc:
        AlertWave.objects.filter(id=wave_id).update(
            status=WaveStatus.FAILED,
            finished_at=datetime.now(tz=UTC),
            error_summary=str(exc)[:240],
        )
        raise

    next_wave_at: datetime | None = None
    next_wave_num: int | None = None
    with transaction.atomic():
        req = BloodRequest.objects.select_for_update().get(id=request_id)
        wave = AlertWave.objects.select_for_update().get(id=wave_id)

        wave.status = WaveStatus.COMPLETED
        wave.finished_at = current
        if allow_rerun:
            wave.matched_count += len(candidates)
            wave.dispatched_count += len(inserted_alert_ids)
        else:
            wave.matched_count = len(candidates)
            wave.dispatched_count = len(inserted_alert_ids)
        wave.save(
            update_fields=[
                "status",
                "finished_at",
                "matched_count",
                "dispatched_count",
                "updated_at",
            ]
        )

        req.current_wave_number = max(req.current_wave_number, wave_number)
        req.current_radius_km = max(req.current_radius_km, radius_km)
        req.alerts_sent_count += len(inserted_alert_ids)

        if (
            wave_number < total_waves
            and req.status == RequestStatus.ACTIVE
            and req.active_pledge_count < req.target_pledge_count
        ):
            candidate_next = current + timedelta(minutes=int(wave_interval_minutes))
            if candidate_next < req.expires_at:
                next_wave_at = candidate_next
                next_wave_num = wave_number + 1
        req.next_wave_at = next_wave_at
        req.save(
            update_fields=[
                "current_wave_number",
                "current_radius_km",
                "alerts_sent_count",
                "next_wave_at",
                "updated_at",
            ]
        )

        record_audit_event(
            action="matching.wave.completed",
            hospital_id=req.hospital_id,
            target_type="alert_wave",
            target_id=str(wave.id),
            metadata={
                "wave_number": wave_number,
                "radius_km": radius_km,
                "match_mode": match_mode,
                "matched_count": len(candidates),
                "dispatched_count": len(inserted_alert_ids),
            },
        )

        if inserted_alert_ids:
            alert_ids_copy = list(inserted_alert_ids)
            transaction.on_commit(
                lambda rid=req.id, wid=wave.id, aids=alert_ids_copy: wave_alerts_created.send(
                    sender=AlertWave,
                    request_id=rid,
                    wave_id=wid,
                    alert_ids=aids,
                )
            )
        if next_wave_at is not None and next_wave_num is not None:
            transaction.on_commit(
                lambda rid=req.id, wn=next_wave_num, sat=next_wave_at: enqueue_wave_job(
                    rid,
                    wave_number=wn,
                    schedule_at=sat,
                )
            )

    return wave


def dispatch_cancellation_alerts(
    request_id: uuid.UUID,
    *,
    closed_status: str,
    now: datetime | None = None,
    batch_size: int = BULK_CHUNK_SIZE,
) -> int:
    """Stamp cancellation_sent_at and cancel PENDING alerts in bounded chunks."""
    current = now or datetime.now(tz=UTC)
    req = BloodRequest.objects.filter(id=request_id).only("id", "hospital_id").first()
    if req is None:
        return 0

    cancelled_ids: list[uuid.UUID] = []
    while True:
        with transaction.atomic():
            rows = list(
                DonationAlert.objects.select_for_update(skip_locked=True)
                .filter(request_id=request_id, cancellation_sent_at__isnull=True)
                .order_by("id")
                .values_list("id", "response_status")[:batch_size]
            )
            if not rows:
                break
            chunk_ids = [r[0] for r in rows]
            pending_ids = [r[0] for r in rows if r[1] == AlertResponse.PENDING]

            DonationAlert.objects.filter(id__in=chunk_ids).update(cancellation_sent_at=current)
            if pending_ids:
                DonationAlert.objects.filter(id__in=pending_ids).update(
                    response_status=AlertResponse.CANCELLED
                )
            cancelled_ids.extend(chunk_ids)

    if cancelled_ids:
        with transaction.atomic():
            record_audit_event(
                action="matching.alerts.cancelled",
                hospital_id=req.hospital_id,
                target_type="blood_request",
                target_id=str(req.id),
                metadata={
                    "status": closed_status,
                    "alerts_cancelled": len(cancelled_ids),
                },
            )
            ids_copy = list(cancelled_ids)
            transaction.on_commit(
                lambda rid=req.id, st=closed_status, aids=ids_copy: (
                    request_cancellations_ready.send(
                        sender=BloodRequest,
                        request_id=rid,
                        status=st,
                        alert_ids=aids,
                    )
                )
            )
    return len(cancelled_ids)


def run_matching_maintenance(
    *,
    now: datetime | None = None,
    batch_size: int = BULK_CHUNK_SIZE,
) -> dict[str, int]:
    """Reap stale waves, expire overdue requests/pledges, and catch up due waves."""
    current = now or datetime.now(tz=UTC)
    stale_cutoff = current - timedelta(minutes=STALE_WAVE_MINUTES)

    stale_waves_reaped = 0
    requests_expired = 0
    pledges_expired = 0
    due_waves_enqueued = 0

    # 1. Reap RUNNING waves stuck longer than 5 minutes.
    stale_ids = list(
        AlertWave.objects.filter(
            status=WaveStatus.RUNNING,
            started_at__lt=stale_cutoff,
        ).values_list("id", flat=True)[:batch_size]
    )
    for wave_id in stale_ids:
        with transaction.atomic():
            wave = (
                AlertWave.objects.select_for_update(of=("self",))
                .select_related("request")
                .filter(id=wave_id, status=WaveStatus.RUNNING, started_at__lt=stale_cutoff)
                .first()
            )
            if wave is None:
                continue
            wave.status = WaveStatus.FAILED
            wave.finished_at = current
            wave.error_summary = "stale_worker_timeout"
            wave.save(update_fields=["status", "finished_at", "error_summary", "updated_at"])
            stale_waves_reaped += 1
            record_audit_event(
                action="matching.wave.reaped",
                hospital_id=wave.request.hospital_id,
                target_type="alert_wave",
                target_id=str(wave.id),
                metadata={
                    "wave_number": wave.wave_number,
                    "reason": "stale_worker_timeout",
                },
            )
            if wave.request.status == RequestStatus.ACTIVE and wave.request.expires_at > current:
                rid = wave.request_id
                wn = wave.wave_number
                transaction.on_commit(
                    lambda request_id=rid, wave_number=wn: enqueue_wave_job(
                        request_id,
                        wave_number=wave_number,
                        allow_rerun=True,
                    )
                )

    # 2. Expire overdue requests (and open PLEDGED pledges on those requests).
    expired_req_ids = list(
        BloodRequest.objects.filter(
            status__in=OPEN_REQUEST_STATUSES,
            expires_at__lte=current,
        ).values_list("id", flat=True)[:batch_size]
    )
    for req_id in expired_req_ids:
        with transaction.atomic():
            req = (
                BloodRequest.objects.select_for_update()
                .filter(
                    id=req_id,
                    status__in=OPEN_REQUEST_STATUSES,
                    expires_at__lte=current,
                )
                .first()
            )
            if req is None:
                continue
            prev_status = req.status
            req.status = RequestStatus.EXPIRED
            req.closed_at = current
            req.next_wave_at = None

            DonorPledge.objects.filter(
                request=req,
                status=PledgeStatus.PLEDGED,
            ).update(
                status=PledgeStatus.EXPIRED,
                checkin_code_hash="",
                updated_at=current,
            )
            remaining_checked_in = DonorPledge.objects.filter(
                request=req,
                status=PledgeStatus.CHECKED_IN,
            ).count()
            req.active_pledge_count = remaining_checked_in
            req.save(
                update_fields=[
                    "status",
                    "closed_at",
                    "next_wave_at",
                    "active_pledge_count",
                    "updated_at",
                ]
            )
            requests_expired += 1
            record_audit_event(
                action="system.request.expired",
                hospital_id=req.hospital_id,
                target_type="blood_request",
                target_id=str(req.id),
                metadata={
                    "previous_status": prev_status,
                    "status": RequestStatus.EXPIRED,
                },
            )
            rid = req.id
            transaction.on_commit(
                lambda request_id=rid: request_closed.send(
                    sender=BloodRequest,
                    request_id=request_id,
                    status=RequestStatus.EXPIRED,
                )
            )

    # 3. Expire overdue pledges on still-open requests and reopen if below target.
    overdue_pledges = list(
        DonorPledge.objects.filter(
            status=PledgeStatus.PLEDGED,
            checkin_expires_at__lte=current,
            request__status__in=(RequestStatus.ACTIVE, RequestStatus.PAUSED_TARGET_MET),
            request__expires_at__gt=current,
        )
        .values_list("id", "request_id")
        .order_by("request_id", "id")[:batch_size]
    )
    for pledge_id, req_id in overdue_pledges:
        with transaction.atomic():
            req = BloodRequest.objects.select_for_update().filter(id=req_id).first()
            if req is None or req.status not in (
                RequestStatus.ACTIVE,
                RequestStatus.PAUSED_TARGET_MET,
            ):
                continue
            pledge = (
                DonorPledge.objects.select_for_update()
                .filter(
                    id=pledge_id,
                    request=req,
                    status=PledgeStatus.PLEDGED,
                    checkin_expires_at__lte=current,
                )
                .first()
            )
            if pledge is None:
                continue

            pledge.status = PledgeStatus.EXPIRED
            pledge.checkin_code_hash = ""
            pledge.save(update_fields=["status", "checkin_code_hash", "updated_at"])

            req.active_pledge_count = max(0, req.active_pledge_count - 1)
            update_fields = ["active_pledge_count", "updated_at"]
            reopened = False
            if (
                req.status == RequestStatus.PAUSED_TARGET_MET
                and req.expires_at > current
                and req.active_pledge_count < req.target_pledge_count
            ):
                req.status = RequestStatus.ACTIVE
                req.next_wave_at = current
                update_fields.extend(["status", "next_wave_at"])
                reopened = True
            req.save(update_fields=update_fields)
            pledges_expired += 1
            if reopened:
                rid = req.id
                transaction.on_commit(
                    lambda request_id=rid: request_activated.send(
                        sender=BloodRequest,
                        request_id=request_id,
                        reason="pledge_expired",
                    )
                )

    # 4. Catch-up due waves for active unexpired requests.
    due_requests = list(
        BloodRequest.objects.select_related("city")
        .filter(
            status=RequestStatus.ACTIVE,
            expires_at__gt=current,
            next_wave_at__lte=current,
        )
        .order_by("next_wave_at", "id")[:batch_size]
    )
    for req in due_requests:
        plan = wave_plan_for_city(req.city, require_isogroup_only=req.require_isogroup_only)
        total_waves = len(plan)
        if req.current_wave_number >= total_waves:
            continue
        next_wave_num = 1 if req.current_wave_number == 0 else req.current_wave_number + 1
        job_id = enqueue_wave_job(req.id, wave_number=next_wave_num)
        if job_id is not None:
            due_waves_enqueued += 1

    counts = {
        "stale_waves_reaped": stale_waves_reaped,
        "requests_expired": requests_expired,
        "pledges_expired": pledges_expired,
        "due_waves_enqueued": due_waves_enqueued,
    }
    logger.info("matching_maintenance_completed", extra={"counts": counts})
    return counts


def accept_donor_alert(
    user,
    alert_id: uuid.UUID,
    *,
    self_check_confirmed: bool,
    ip_hash: str = "",
) -> PledgeCreatedResult:
    """Accept a pending donor alert and create the corresponding pledge atomically."""
    ref = DonationAlert.objects.filter(id=alert_id, donor=user).only("id", "request_id").first()
    if ref is None:
        raise NotFound("Alert not found.")

    now = datetime.now(tz=UTC)
    with transaction.atomic():
        # Lock BloodRequest before DonationAlert to match wave/pledge lock ordering.
        BloodRequest.objects.select_for_update().filter(id=ref.request_id).first()
        alert = DonationAlert.objects.select_for_update().filter(id=alert_id, donor=user).first()
        if alert is None:
            raise NotFound("Alert not found.")
        if alert.response_status == AlertResponse.ACCEPTED:
            raise AlertConflictError(
                "This alert has already been accepted.",
                code="alert_already_accepted",
            )
        if alert.response_status == AlertResponse.DECLINED:
            raise AlertConflictError(
                "This alert has already been declined.",
                code="alert_already_declined",
            )
        if (
            alert.response_status == AlertResponse.CANCELLED
            or alert.cancellation_sent_at is not None
        ):
            raise AlertConflictError(
                "This request is no longer accepting responses.",
                code="alert_cancelled",
            )

        result = create_donor_pledge(
            user,
            alert.request_id,
            self_check_confirmed=self_check_confirmed,
            ip_hash=ip_hash,
        )
        alert.response_status = AlertResponse.ACCEPTED
        alert.responded_at = now
        if alert.read_at is None:
            alert.read_at = now
        alert.save(update_fields=["response_status", "responded_at", "read_at"])
    return result


def decline_donor_alert(
    user,
    alert_id: uuid.UUID,
    *,
    ip_hash: str = "",
) -> DonationAlert:
    """Decline a pending donor alert and record an immutable audit event."""
    now = datetime.now(tz=UTC)
    with transaction.atomic():
        alert = (
            DonationAlert.objects.select_for_update(of=("self",))
            .select_related("request", "request__hospital", "wave")
            .filter(id=alert_id, donor=user)
            .first()
        )
        if alert is None:
            raise NotFound("Alert not found.")
        if alert.response_status != AlertResponse.PENDING:
            raise AlertConflictError(
                "Only pending alerts can be declined.",
                code="alert_already_responded",
            )

        alert.response_status = AlertResponse.DECLINED
        alert.responded_at = now
        if alert.read_at is None:
            alert.read_at = now
        alert.save(update_fields=["response_status", "responded_at", "read_at"])

        record_audit_event(
            action="donor.alert.declined",
            actor=user,
            hospital_id=alert.request.hospital_id,
            target_type="donation_alert",
            target_id=str(alert.id),
            metadata={"status": AlertResponse.DECLINED},
            ip_hash=ip_hash,
        )
    return alert
