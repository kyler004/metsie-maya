"""Signal receivers wiring donor account erasure and portability export to request records."""

from __future__ import annotations

from collections import Counter
from typing import Any

from django.db import transaction
from django.dispatch import receiver

from apps.donors.signals import donor_erasing, donor_export_collect
from apps.requests.models import (
    ACTIVE_PLEDGE_STATUSES,
    BloodRequest,
    Donation,
    DonorPledge,
    PledgeStatus,
    RequestStatus,
)
from apps.requests.signals import request_activated


@receiver(donor_erasing)
def handle_donor_erasing(sender, *, user, now, **kwargs) -> None:
    """Cancel active pledges, reopen affected requests if unexpired, and anonymize history."""
    active_pledges = list(
        DonorPledge.objects.select_for_update()
        .filter(donor=user, status__in=ACTIVE_PLEDGE_STATUSES)
        .only("id", "request_id")
    )
    if active_pledges:
        counts_by_request = Counter(p.request_id for p in active_pledges)
        affected_ids = sorted(counts_by_request.keys(), key=str)

        requests_by_id = {
            req.id: req
            for req in BloodRequest.objects.select_for_update()
            .filter(id__in=affected_ids)
            .order_by("id")
        }

        DonorPledge.objects.filter(id__in=[p.id for p in active_pledges]).update(
            status=PledgeStatus.CANCELLED,
            donor=None,
            donor_alias="",
            checkin_code_hash="",
            updated_at=now,
        )

        for req_id in affected_ids:
            req = requests_by_id.get(req_id)
            if req is None:
                continue
            decrement = counts_by_request[req_id]
            req.active_pledge_count = max(0, req.active_pledge_count - decrement)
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
            req.updated_at = now
            req.save(update_fields=update_fields)
            if reopened:
                rid = req.id
                transaction.on_commit(
                    lambda request_id=rid: request_activated.send(
                        sender=BloodRequest,
                        request_id=request_id,
                        reason="pledge_erased",
                    )
                )

    # Anonymize all remaining historical pledges for this donor (never exposing old aliases/hashes).
    DonorPledge.objects.filter(donor=user).update(
        donor=None,
        donor_alias="",
        checkin_code_hash="",
        updated_at=now,
    )

    # Preserve anonymous hospital donation counts while severing the link to the erased user.
    Donation.objects.filter(donor=user).update(donor=None)


@receiver(donor_export_collect)
def handle_donor_export_collect(sender, *, user, **kwargs) -> dict[str, list[dict[str, Any]]]:
    """Collect a donor's own pledge and donation history (excluding secret hashes)."""
    pledges: list[dict[str, Any]] = []
    for pledge in (
        DonorPledge.objects.filter(donor=user)
        .select_related("request", "request__hospital")
        .order_by("-created_at", "-id")
        .iterator(chunk_size=500)
    ):
        pledges.append(
            {
                "id": str(pledge.id),
                "request_id": str(pledge.request_id),
                "hospital_name": pledge.request.hospital.name,
                "blood_group_needed": pledge.request.blood_group_needed,
                "distance_band": pledge.distance_band,
                "status": pledge.status,
                "self_check_confirmed_at": pledge.self_check_confirmed_at.isoformat(),
                "completed_at": pledge.completed_at.isoformat() if pledge.completed_at else None,
                "created_at": pledge.created_at.isoformat(),
            }
        )

    donations: list[dict[str, Any]] = []
    for donation in (
        Donation.objects.filter(donor=user)
        .select_related("hospital")
        .order_by("-donated_at", "-id")
        .iterator(chunk_size=500)
    ):
        donations.append(
            {
                "id": str(donation.id),
                "hospital_id": str(donation.hospital_id),
                "hospital_name": donation.hospital.name,
                "request_id": str(donation.request_id) if donation.request_id else None,
                "blood_group_at_donation": donation.blood_group_at_donation,
                "donated_at": donation.donated_at.isoformat(),
                "created_at": donation.created_at.isoformat(),
            }
        )

    return {"pledges": pledges, "donations": donations}
