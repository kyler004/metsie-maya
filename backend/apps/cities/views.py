"""Public reference and platform-admin DRF views for cities and hospitals."""

from __future__ import annotations

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User, UserRole
from apps.accounts.permissions import IsPlatformAdmin
from apps.cities.models import City, Hospital, HospitalStatus
from apps.cities.serializers import (
    AdminCitySerializer,
    AdminHospitalCreateSerializer,
    AdminHospitalSerializer,
    AdminSummarySerializer,
    HospitalSuspendSerializer,
    PublicCitySerializer,
    PublicHospitalSerializer,
)
from apps.cities.services import (
    create_city,
    create_hospital,
    suspend_hospital,
    update_city,
    verify_hospital,
)
from apps.core.pagination import DefaultCursorPagination
from apps.core.ratelimit import enforce_rate_limit, get_client_ip_hash


class CitySlugCursorPagination(DefaultCursorPagination):
    ordering = ("slug", "id")


class HospitalNameCursorPagination(DefaultCursorPagination):
    ordering = ("name", "id")


class PublicCityListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = PublicCitySerializer
    pagination_class = CitySlugCursorPagination

    def get_queryset(self):
        return City.objects.filter(is_active=True).order_by("slug", "id")

    @extend_schema(tags=["Public Reference"])
    def get(self, request, *args, **kwargs):
        enforce_rate_limit(
            f"pub:cities:{get_client_ip_hash(request)}",
            limit=60,
            window_seconds=60,
        )
        return super().get(request, *args, **kwargs)


class PublicCityHospitalListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = PublicHospitalSerializer
    pagination_class = HospitalNameCursorPagination

    def get_queryset(self):
        city = get_object_or_404(City, slug=self.kwargs["slug"], is_active=True)
        return Hospital.objects.filter(
            city=city,
            status=HospitalStatus.VERIFIED,
        ).order_by("name", "id")

    @extend_schema(tags=["Public Reference"])
    def get(self, request, *args, **kwargs):
        enforce_rate_limit(
            f"pub:hospitals:{get_client_ip_hash(request)}",
            limit=60,
            window_seconds=60,
        )
        return super().get(request, *args, **kwargs)


class AdminSummaryView(APIView):
    permission_classes = [IsPlatformAdmin]

    @extend_schema(responses={200: AdminSummarySerializer}, tags=["Admin"])
    def get(self, _request):
        city_stats = City.objects.aggregate(
            cities_total=Count("id"),
            cities_active=Count("id", filter=Q(is_active=True)),
        )
        hospital_stats = Hospital.objects.aggregate(
            hospitals_verified=Count("id", filter=Q(status=HospitalStatus.VERIFIED)),
            hospitals_pending=Count("id", filter=Q(status=HospitalStatus.PENDING)),
            hospitals_suspended=Count("id", filter=Q(status=HospitalStatus.SUSPENDED)),
        )
        user_stats = User.objects.filter(deleted_at__isnull=True).aggregate(
            users_donors=Count("id", filter=Q(role=UserRole.DONOR)),
            users_hospital_staff=Count("id", filter=Q(role=UserRole.HOSPITAL_STAFF)),
        )
        from apps.donors.models import BloodGroup, DonorProfile

        donors_available = (
            DonorProfile.objects.filter(is_available=True)
            .exclude(blood_group=BloodGroup.UNKNOWN)
            .count()
        )
        payload = {
            **city_stats,
            **hospital_stats,
            **user_stats,
            "donors_available": donors_available,
        }
        return Response(payload, status=status.HTTP_200_OK)


class AdminCityListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdmin]
    serializer_class = AdminCitySerializer
    pagination_class = CitySlugCursorPagination
    queryset = City.objects.all().order_by("slug", "id")

    @extend_schema(tags=["Admin"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=AdminCitySerializer,
        responses={201: AdminCitySerializer},
        tags=["Admin"],
    )
    def post(self, request, *args, **kwargs):
        enforce_rate_limit(f"admin:write:{request.user.id}", limit=30, window_seconds=60)
        serializer = AdminCitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        city = create_city(
            dict(serializer.validated_data),
            actor=request.user,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(AdminCitySerializer(city).data, status=status.HTTP_201_CREATED)


class AdminCityDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdmin]
    serializer_class = AdminCitySerializer
    queryset = City.objects.all()
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(tags=["Admin"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=AdminCitySerializer,
        responses={200: AdminCitySerializer},
        tags=["Admin"],
    )
    def patch(self, request, *args, **kwargs):
        enforce_rate_limit(f"admin:write:{request.user.id}", limit=30, window_seconds=60)
        city = self.get_object()
        serializer = AdminCitySerializer(city, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        city = update_city(
            city,
            dict(serializer.validated_data),
            actor=request.user,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(AdminCitySerializer(city).data, status=status.HTTP_200_OK)


class AdminHospitalListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdmin]
    serializer_class = AdminHospitalSerializer

    def get_queryset(self):
        qs = Hospital.objects.select_related("city").order_by("-created_at", "-id")
        status_param = self.request.query_params.get("status")
        if status_param:
            cleaned = status_param.strip().upper()
            if cleaned not in HospitalStatus.values:
                raise ValidationError({"status": f"Must be one of {HospitalStatus.values}."})
            qs = qs.filter(status=cleaned)
        city_slug = self.request.query_params.get("city_slug")
        if city_slug:
            qs = qs.filter(city__slug=city_slug.strip().lower())
        return qs

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, description="Filter by PENDING, VERIFIED, SUSPENDED."),
            OpenApiParameter("city_slug", str, description="Filter by city slug."),
        ],
        tags=["Admin"],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=AdminHospitalCreateSerializer,
        responses={201: AdminHospitalSerializer},
        tags=["Admin"],
    )
    def post(self, request, *args, **kwargs):
        enforce_rate_limit(f"admin:write:{request.user.id}", limit=30, window_seconds=60)
        serializer = AdminHospitalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hospital = create_hospital(
            dict(serializer.validated_data),
            actor=request.user,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(AdminHospitalSerializer(hospital).data, status=status.HTTP_201_CREATED)


class AdminHospitalVerifyView(APIView):
    permission_classes = [IsPlatformAdmin]

    @extend_schema(
        request=None,
        responses={200: AdminHospitalSerializer},
        tags=["Admin"],
    )
    def post(self, request, pk):
        enforce_rate_limit(f"admin:write:{request.user.id}", limit=30, window_seconds=60)
        get_object_or_404(Hospital, pk=pk)
        hospital = verify_hospital(
            pk,
            actor=request.user,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(AdminHospitalSerializer(hospital).data, status=status.HTTP_200_OK)


class AdminHospitalSuspendView(APIView):
    permission_classes = [IsPlatformAdmin]

    @extend_schema(
        request=HospitalSuspendSerializer,
        responses={200: AdminHospitalSerializer},
        tags=["Admin"],
    )
    def post(self, request, pk):
        enforce_rate_limit(f"admin:write:{request.user.id}", limit=30, window_seconds=60)
        get_object_or_404(Hospital, pk=pk)
        serializer = HospitalSuspendSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        hospital = suspend_hospital(
            pk,
            reason=serializer.validated_data["reason"],
            actor=request.user,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(AdminHospitalSerializer(hospital).data, status=status.HTTP_200_OK)
