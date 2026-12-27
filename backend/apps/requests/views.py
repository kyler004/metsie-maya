"""DRF views for family tickets, hospital console request management, and donor pledges."""

from __future__ import annotations

import uuid

from django.db import transaction
from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsDonor, IsVerifiedHospitalStaff
from apps.accounts.views import _AuthPublicAPIView
from apps.core.idempotency import (
    compute_request_hash,
    extract_idempotency_key,
    lookup_idempotent_response,
    store_idempotent_response,
)
from apps.core.pagination import DefaultCursorPagination
from apps.core.ratelimit import get_client_ip_hash
from apps.requests.models import BloodRequest, Donation, DonorPledge, RequestStatus
from apps.requests.serializers import (
    DonorDonationSerializer,
    DonorPledgeCreatedSerializer,
    DonorPledgeCreateSerializer,
    DonorPledgeSerializer,
    FamilyOtpRequestResponseSerializer,
    FamilyOtpRequestSerializer,
    FamilyOtpVerifyResponseSerializer,
    FamilyOtpVerifySerializer,
    FamilyTicketCreateSerializer,
    FamilyTicketSubmittedSerializer,
    FamilyTicketTrackSerializer,
    HospitalCheckinResponseSerializer,
    HospitalCheckinSerializer,
    HospitalDeferPledgeResponseSerializer,
    HospitalDeferPledgeSerializer,
    HospitalRequestCreateSerializer,
    HospitalRequestDetailSerializer,
    HospitalRequestExtendSerializer,
    HospitalRequestSerializer,
    HospitalSummarySerializer,
    HospitalTicketApproveSerializer,
    HospitalTicketRejectSerializer,
)
from apps.requests.services import (
    approve_family_ticket,
    cancel_donor_pledge,
    checkin_and_complete_donation,
    close_or_fulfill_request,
    create_donor_pledge,
    create_hospital_request,
    defer_pledge_at_site,
    extend_hospital_request,
    get_hospital_summary,
    get_tracked_family_ticket,
    reject_family_ticket,
    request_family_otp,
    submit_family_ticket,
    validate_family_submission_proof,
    verify_family_otp,
)


class FamilyOtpRequestView(_AuthPublicAPIView):
    @extend_schema(
        request=FamilyOtpRequestSerializer,
        responses={200: FamilyOtpRequestResponseSerializer},
        tags=["Family Tickets"],
    )
    def post(self, request):
        serializer = FamilyOtpRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = request_family_otp(
            serializer.validated_data["phone"],
            locale=serializer.validated_data["locale"],
            ip_hash=get_client_ip_hash(request),
        )
        return Response(
            {
                "challenge_id": result.challenge_id,
                "expires_in": result.expires_in_seconds,
            },
            status=status.HTTP_200_OK,
        )


class FamilyOtpVerifyView(_AuthPublicAPIView):
    @extend_schema(
        request=FamilyOtpVerifySerializer,
        responses={200: FamilyOtpVerifyResponseSerializer},
        tags=["Family Tickets"],
    )
    def post(self, request):
        serializer = FamilyOtpVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = verify_family_otp(
            challenge_id=serializer.validated_data["challenge_id"],
            raw_phone=serializer.validated_data["phone"],
            code=serializer.validated_data["code"],
            ip_hash=get_client_ip_hash(request),
        )
        return Response(
            {
                "family_submit_token": result.family_submit_token,
                "expires_in": result.expires_in_seconds,
            },
            status=status.HTTP_200_OK,
        )


class FamilyTicketCreateView(_AuthPublicAPIView):
    @extend_schema(
        request=FamilyTicketCreateSerializer,
        responses={201: FamilyTicketSubmittedSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description="Optional key to deduplicate mobile retries for 24 hours.",
            ),
        ],
        tags=["Family Tickets"],
    )
    def post(self, request):
        serializer = FamilyTicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        normalized_phone, phone_bidx = validate_family_submission_proof(
            family_submit_token=data["family_submit_token"],
            raw_phone=data["phone"],
        )
        idem_key = extract_idempotency_key(request)
        scope = f"family_ticket:{phone_bidx}"
        req_hash = compute_request_hash(
            {
                "phone_bidx": phone_bidx,
                "hospital_id": str(data["hospital_id"]),
                "blood_group_needed": data["blood_group_needed"],
                "units_needed": data["units_needed"],
                "urgency": data["urgency"],
                "ward_bed_ref": data["ward_bed_ref"],
                "notes_public": data["notes_public"],
            }
        )
        if idem_key:
            cached = lookup_idempotent_response(
                scope=scope,
                raw_key=idem_key,
                request_hash=req_hash,
            )
            if cached is not None:
                cached_status, cached_body = cached
                return Response(cached_body, status=cached_status)

        with transaction.atomic():
            req, tracking_token = submit_family_ticket(
                normalized_phone=normalized_phone,
                phone_bidx=phone_bidx,
                hospital_id=data["hospital_id"],
                blood_group_needed=data["blood_group_needed"],
                units_needed=data["units_needed"],
                urgency=data["urgency"],
                ward_bed_ref=data["ward_bed_ref"],
                notes_public=data["notes_public"],
                ip_hash=get_client_ip_hash(request),
            )
            payload = {
                "id": str(req.id),
                "status": req.status,
                "urgency": req.urgency,
                "blood_group_needed": req.blood_group_needed,
                "units_needed": req.units_needed,
                "target_pledge_count": req.target_pledge_count,
                "hospital_id": str(req.hospital_id),
                "hospital_name": req.hospital.name,
                "tracking_token": tracking_token,
                "tracking_path": f"/track/{tracking_token}",
                "expires_at": req.expires_at.isoformat(),
                "created_at": req.created_at.isoformat(),
            }
            if idem_key:
                resp_status, payload = store_idempotent_response(
                    scope=scope,
                    raw_key=idem_key,
                    request_hash=req_hash,
                    response_status=status.HTTP_201_CREATED,
                    response_body=payload,
                )
                return Response(payload, status=resp_status)
        return Response(payload, status=status.HTTP_201_CREATED)


class FamilyTicketTrackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: FamilyTicketTrackSerializer}, tags=["Family Tickets"])
    def get(self, request, token: str):
        req = get_tracked_family_ticket(token, ip_hash=get_client_ip_hash(request))
        return Response(FamilyTicketTrackSerializer(req).data, status=status.HTTP_200_OK)


class HospitalSummaryView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(responses={200: HospitalSummarySerializer}, tags=["Hospital"])
    def get(self, request):
        return Response(get_hospital_summary(request.user), status=status.HTTP_200_OK)


class HospitalQueueListView(generics.ListAPIView):
    permission_classes = [IsVerifiedHospitalStaff]
    serializer_class = HospitalRequestSerializer

    def get_queryset(self):
        return (
            BloodRequest.objects.select_related("city")
            .filter(
                hospital_id=self.request.user.hospital_id,
                status=RequestStatus.PENDING_HOSPITAL_APPROVAL,
            )
            .order_by("-created_at", "-id")
        )

    @extend_schema(tags=["Hospital"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class HospitalTicketApproveView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(
        request=HospitalTicketApproveSerializer,
        responses={200: HospitalRequestSerializer},
        tags=["Hospital"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = HospitalTicketApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = approve_family_ticket(
            request.user,
            pk,
            dict(serializer.validated_data),
            ip_hash=get_client_ip_hash(request),
        )
        return Response(HospitalRequestSerializer(req).data, status=status.HTTP_200_OK)


class HospitalTicketRejectView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(
        request=HospitalTicketRejectSerializer,
        responses={200: HospitalRequestSerializer},
        tags=["Hospital"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = HospitalTicketRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = reject_family_ticket(
            request.user,
            pk,
            reason=serializer.validated_data["reason"],
            ip_hash=get_client_ip_hash(request),
        )
        return Response(HospitalRequestSerializer(req).data, status=status.HTTP_200_OK)


class HospitalRequestListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsVerifiedHospitalStaff]
    serializer_class = HospitalRequestSerializer

    def get_queryset(self):
        qs = (
            BloodRequest.objects.select_related("city")
            .filter(hospital_id=self.request.user.hospital_id)
            .order_by("-created_at", "-id")
        )
        status_filter = self.request.query_params.get("status")
        if status_filter:
            valid = {choice.value for choice in RequestStatus}
            normalized = status_filter.strip().upper()
            if normalized not in valid:
                raise ValidationError({"status": "Invalid request status filter."})
            qs = qs.filter(status=normalized)
        return qs

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, description="Optional BloodRequest status filter."),
        ],
        tags=["Hospital"],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=HospitalRequestCreateSerializer,
        responses={201: HospitalRequestSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description="Optional key to deduplicate mobile retries for 24 hours.",
            ),
        ],
        tags=["Hospital"],
    )
    def post(self, request, *args, **kwargs):
        serializer = HospitalRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        idem_key = extract_idempotency_key(request)
        scope = f"hospital_req:{request.user.hospital_id}"
        req_hash = compute_request_hash(data)
        if idem_key:
            cached = lookup_idempotent_response(
                scope=scope,
                raw_key=idem_key,
                request_hash=req_hash,
            )
            if cached is not None:
                cached_status, cached_body = cached
                return Response(cached_body, status=cached_status)

        with transaction.atomic():
            req = create_hospital_request(
                request.user,
                data,
                ip_hash=get_client_ip_hash(request),
            )
            payload = HospitalRequestSerializer(req).data
            if idem_key:
                resp_status, payload = store_idempotent_response(
                    scope=scope,
                    raw_key=idem_key,
                    request_hash=req_hash,
                    response_status=status.HTTP_201_CREATED,
                    response_body=payload,
                )
                return Response(payload, status=resp_status)
        return Response(payload, status=status.HTTP_201_CREATED)


class HospitalRequestDetailView(generics.RetrieveAPIView):
    permission_classes = [IsVerifiedHospitalStaff]
    serializer_class = HospitalRequestDetailSerializer

    def get_queryset(self):
        return (
            BloodRequest.objects.select_related("city")
            .prefetch_related(
                Prefetch(
                    "pledges",
                    queryset=DonorPledge.objects.order_by("-created_at", "-id"),
                )
            )
            .filter(hospital_id=self.request.user.hospital_id)
        )

    @extend_schema(tags=["Hospital"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class HospitalRequestCheckinView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(
        request=HospitalCheckinSerializer,
        responses={200: HospitalCheckinResponseSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description="Optional key to deduplicate check-in desk retries for 24 hours.",
            ),
        ],
        tags=["Hospital"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = HospitalCheckinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["code"]
        verified_group = serializer.validated_data.get("verified_blood_group")

        idem_key = extract_idempotency_key(request)
        scope = f"hospital_checkin:{request.user.hospital_id}:{pk}"
        req_hash = compute_request_hash(
            {"code": code.strip().upper(), "verified_blood_group": verified_group}
        )
        if idem_key:
            cached = lookup_idempotent_response(
                scope=scope,
                raw_key=idem_key,
                request_hash=req_hash,
            )
            if cached is not None:
                cached_status, cached_body = cached
                return Response(cached_body, status=cached_status)

        with transaction.atomic():
            donation, pledge, req = checkin_and_complete_donation(
                request.user,
                pk,
                code,
                verified_blood_group=verified_group,
                ip_hash=get_client_ip_hash(request),
            )
            payload = {
                "donation_id": str(donation.id),
                "pledge_id": str(pledge.id),
                "request_id": str(req.id),
                "request_status": req.status,
                "blood_group_at_donation": donation.blood_group_at_donation,
                "donated_at": donation.donated_at.isoformat(),
                "active_pledge_count": req.active_pledge_count,
                "completed_donation_count": req.completed_donation_count,
            }
            if idem_key:
                resp_status, payload = store_idempotent_response(
                    scope=scope,
                    raw_key=idem_key,
                    request_hash=req_hash,
                    response_status=status.HTTP_200_OK,
                    response_body=payload,
                )
                return Response(payload, status=resp_status)
        return Response(payload, status=status.HTTP_200_OK)


class HospitalDeferPledgeView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(
        request=HospitalDeferPledgeSerializer,
        responses={200: HospitalDeferPledgeResponseSerializer},
        tags=["Hospital"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = HospitalDeferPledgeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pledge, req = defer_pledge_at_site(
            request.user,
            pk,
            serializer.validated_data["pledge_id"],
            eligible_after=serializer.validated_data.get("eligible_after"),
            ip_hash=get_client_ip_hash(request),
        )
        return Response(
            {
                "pledge_id": pledge.id,
                "pledge_status": pledge.status,
                "request_id": req.id,
                "request_status": req.status,
                "active_pledge_count": req.active_pledge_count,
            },
            status=status.HTTP_200_OK,
        )


class HospitalRequestExtendView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(
        request=HospitalRequestExtendSerializer,
        responses={200: HospitalRequestSerializer},
        tags=["Hospital"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = HospitalRequestExtendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = extend_hospital_request(
            request.user,
            pk,
            extend_hours=serializer.validated_data["extend_hours"],
            ip_hash=get_client_ip_hash(request),
        )
        return Response(HospitalRequestSerializer(req).data, status=status.HTTP_200_OK)


class HospitalRequestFulfillView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(request=None, responses={200: HospitalRequestSerializer}, tags=["Hospital"])
    def post(self, request, pk: uuid.UUID):
        req = close_or_fulfill_request(
            request.user,
            pk,
            target_status=RequestStatus.FULFILLED,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(HospitalRequestSerializer(req).data, status=status.HTTP_200_OK)


class HospitalRequestCloseView(APIView):
    permission_classes = [IsVerifiedHospitalStaff]

    @extend_schema(request=None, responses={200: HospitalRequestSerializer}, tags=["Hospital"])
    def post(self, request, pk: uuid.UUID):
        req = close_or_fulfill_request(
            request.user,
            pk,
            target_status=RequestStatus.CLOSED,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(HospitalRequestSerializer(req).data, status=status.HTTP_200_OK)


class DonorPledgeCreateView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(
        request=DonorPledgeCreateSerializer,
        responses={201: DonorPledgeCreatedSerializer},
        tags=["Donor"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = DonorPledgeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = create_donor_pledge(
            request.user,
            pk,
            self_check_confirmed=serializer.validated_data["self_check_confirmed"],
            ip_hash=get_client_ip_hash(request),
        )
        data = DonorPledgeSerializer(result.pledge).data
        data["checkin_code"] = result.checkin_code
        data["qr_payload"] = result.qr_payload
        return Response(data, status=status.HTTP_201_CREATED)


class DonorPledgeListView(generics.ListAPIView):
    permission_classes = [IsDonor]
    serializer_class = DonorPledgeSerializer

    def get_queryset(self):
        return (
            DonorPledge.objects.select_related("request", "request__hospital")
            .filter(donor=self.request.user)
            .order_by("-created_at", "-id")
        )

    @extend_schema(tags=["Donor"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class DonorPledgeCancelView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(request=None, responses={200: DonorPledgeSerializer}, tags=["Donor"])
    def post(self, request, pk: uuid.UUID):
        pledge = cancel_donor_pledge(request.user, pk, ip_hash=get_client_ip_hash(request))
        return Response(DonorPledgeSerializer(pledge).data, status=status.HTTP_200_OK)


class DonationDateCursorPagination(DefaultCursorPagination):
    ordering = ("-donated_at", "-id")


class DonorDonationListView(generics.ListAPIView):
    permission_classes = [IsDonor]
    serializer_class = DonorDonationSerializer
    pagination_class = DonationDateCursorPagination

    def get_queryset(self):
        return (
            Donation.objects.select_related("hospital")
            .filter(donor=self.request.user)
            .order_by("-donated_at", "-id")
        )

    @extend_schema(tags=["Donor"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
