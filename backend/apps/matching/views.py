"""DRF views for the donor alert inbox, acceptance, and decline endpoints."""

from __future__ import annotations

import uuid

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsDonor
from apps.core.pagination import DefaultCursorPagination
from apps.core.ratelimit import get_client_ip_hash
from apps.matching.models import AlertResponse, DonationAlert
from apps.matching.serializers import DonorAlertAcceptSerializer, DonorAlertSerializer
from apps.matching.services import accept_donor_alert, decline_donor_alert
from apps.requests.serializers import DonorPledgeCreatedSerializer, DonorPledgeSerializer


class AlertSentCursorPagination(DefaultCursorPagination):
    ordering = ("-sent_at", "-id")


class DonorAlertListView(generics.ListAPIView):
    permission_classes = [IsDonor]
    serializer_class = DonorAlertSerializer
    pagination_class = AlertSentCursorPagination

    def get_queryset(self):
        qs = (
            DonationAlert.objects.select_related("request", "request__hospital", "wave")
            .filter(donor=self.request.user)
            .order_by("-sent_at", "-id")
        )
        status_param = self.request.query_params.get("status")
        if status_param:
            valid = {choice.value for choice in AlertResponse}
            normalized = status_param.strip().upper()
            if normalized not in valid:
                raise ValidationError({"status": "Invalid alert response status filter."})
            qs = qs.filter(response_status=normalized)
        return qs

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "status",
                str,
                description=(
                    "Optional filter by alert response status "
                    "(PENDING/ACCEPTED/DECLINED/CANCELLED)."
                ),
            ),
        ],
        tags=["Donor"],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class DonorAlertAcceptView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(
        request=DonorAlertAcceptSerializer,
        responses={201: DonorPledgeCreatedSerializer},
        tags=["Donor"],
    )
    def post(self, request, pk: uuid.UUID):
        serializer = DonorAlertAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = accept_donor_alert(
            request.user,
            pk,
            self_check_confirmed=serializer.validated_data["self_check_confirmed"],
            ip_hash=get_client_ip_hash(request),
        )
        data = DonorPledgeSerializer(result.pledge).data
        data["checkin_code"] = result.checkin_code
        data["qr_payload"] = result.qr_payload
        return Response(data, status=status.HTTP_201_CREATED)


class DonorAlertDeclineView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(
        request=None,
        responses={200: DonorAlertSerializer},
        tags=["Donor"],
    )
    def post(self, request, pk: uuid.UUID):
        alert = decline_donor_alert(request.user, pk, ip_hash=get_client_ip_hash(request))
        return Response(DonorAlertSerializer(alert).data, status=status.HTTP_200_OK)
