"""DRF views for donor profile, availability, snapped coordinates, export, and erasure."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsDonor
from apps.accounts.views import _clear_refresh_cookie
from apps.core.ratelimit import get_client_ip_hash
from apps.donors.serializers import (
    DonorAvailabilitySerializer,
    DonorExportSerializer,
    DonorLocationUpdateSerializer,
    DonorProfileSerializer,
    DonorProfileUpdateSerializer,
)
from apps.donors.services import (
    erase_donor_account,
    export_donor_data,
    get_or_create_donor_profile,
    set_donor_availability,
    update_donor_location,
    update_donor_profile,
)


class DonorProfileView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(responses={200: DonorProfileSerializer}, tags=["Donor"])
    def get(self, request):
        profile = get_or_create_donor_profile(request.user)
        return Response(DonorProfileSerializer(profile).data, status=status.HTTP_200_OK)

    @extend_schema(
        request=DonorProfileUpdateSerializer,
        responses={200: DonorProfileSerializer},
        tags=["Donor"],
    )
    def patch(self, request):
        serializer = DonorProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = update_donor_profile(
            request.user,
            dict(serializer.validated_data),
            ip_hash=get_client_ip_hash(request),
        )
        return Response(DonorProfileSerializer(profile).data, status=status.HTTP_200_OK)


class DonorAvailabilityView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(
        request=DonorAvailabilitySerializer,
        responses={200: DonorProfileSerializer},
        tags=["Donor"],
    )
    def put(self, request):
        serializer = DonorAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = set_donor_availability(
            request.user,
            is_available=serializer.validated_data["is_available"],
            ip_hash=get_client_ip_hash(request),
        )
        return Response(DonorProfileSerializer(profile).data, status=status.HTTP_200_OK)


class DonorLocationView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(
        request=DonorLocationUpdateSerializer,
        responses={200: DonorProfileSerializer},
        tags=["Donor"],
    )
    def put(self, request):
        serializer = DonorLocationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        profile = update_donor_location(
            request.user,
            home_lat=data.get("home_lat"),
            home_lng=data.get("home_lng"),
            work_lat=data.get("work_lat"),
            work_lng=data.get("work_lng"),
            clear_work=bool(data.get("clear_work", False)),
            ip_hash=get_client_ip_hash(request),
        )
        return Response(DonorProfileSerializer(profile).data, status=status.HTTP_200_OK)


class DonorExportView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(responses={200: DonorExportSerializer}, tags=["Donor"])
    def get(self, request):
        payload = export_donor_data(request.user, ip_hash=get_client_ip_hash(request))
        return Response(payload, status=status.HTTP_200_OK)


class DonorErasureView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(request=None, responses={204: None}, tags=["Donor"])
    def delete(self, request):
        erase_donor_account(request.user, ip_hash=get_client_ip_hash(request))
        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response
