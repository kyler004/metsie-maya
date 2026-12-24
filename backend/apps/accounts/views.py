"""DRF views for authentication, MFA, session management, and admin audit logs."""

from __future__ import annotations

import uuid

from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsPlatformAdmin, IsStaffOrAdmin
from apps.accounts.serializers import (
    AuditLogSerializer,
    LoginResponseSerializer,
    MfaEnrollResponseSerializer,
    MfaVerifyResponseSerializer,
    MfaVerifySerializer,
    OtpRequestResponseSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    SessionResponseSerializer,
    StaffLoginSerializer,
    UserSummarySerializer,
)
from apps.accounts.services import (
    enroll_mfa,
    login_staff_or_admin,
    logout_session,
    request_donor_otp,
    rotate_refresh_token,
    verify_donor_otp,
    verify_mfa_enrollment,
    verify_mfa_login,
)
from apps.core.models import AuditLog
from apps.core.ratelimit import get_client_ip_hash

_REFRESH_COOKIE_PATH = "/api/v1/auth/"


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=raw_token,
        max_age=int(settings.REFRESH_TOKEN_TTL_DAYS) * 86400,
        httponly=True,
        secure=bool(settings.COOKIE_SECURE),
        samesite="Lax",
        path=_REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=_REFRESH_COOKIE_PATH,
        samesite="Lax",
    )


def _session_response(session) -> Response:
    payload = {
        "access_token": session.access_token,
        "expires_in": session.expires_in_seconds,
        "user": UserSummarySerializer(session.user).data,
    }
    response = Response(payload, status=status.HTTP_200_OK)
    if session.refresh_token:
        _set_refresh_cookie(response, session.refresh_token)
    return response


class _AuthPublicAPIView(APIView):
    """Public auth endpoint keeping Bearer challenge header so failures return 401."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request) -> str:
        return "Bearer"


class OtpRequestView(_AuthPublicAPIView):
    @extend_schema(
        request=OtpRequestSerializer,
        responses={200: OtpRequestResponseSerializer},
        tags=["Auth"],
    )
    def post(self, request):
        serializer = OtpRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = request_donor_otp(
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


class OtpVerifyView(_AuthPublicAPIView):
    @extend_schema(
        request=OtpVerifySerializer,
        responses={200: SessionResponseSerializer},
        tags=["Auth"],
    )
    def post(self, request):
        serializer = OtpVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = verify_donor_otp(
            challenge_id=serializer.validated_data["challenge_id"],
            raw_phone=serializer.validated_data["phone"],
            code=serializer.validated_data["code"],
            display_name=serializer.validated_data["display_name"],
            preferred_locale=serializer.validated_data["preferred_locale"],
            ip_hash=get_client_ip_hash(request),
        )
        return _session_response(session)


class StaffLoginView(_AuthPublicAPIView):
    @extend_schema(
        request=StaffLoginSerializer,
        responses={200: LoginResponseSerializer},
        tags=["Auth"],
    )
    def post(self, request):
        serializer = StaffLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = login_staff_or_admin(
            serializer.validated_data["email"],
            serializer.validated_data["password"],
            ip_hash=get_client_ip_hash(request),
        )
        if result.mfa_required:
            return Response(
                {
                    "mfa_required": True,
                    "mfa_challenge_token": result.mfa_challenge_token,
                },
                status=status.HTTP_200_OK,
            )
        assert result.session is not None
        payload = {
            "mfa_required": False,
            "access_token": result.session.access_token,
            "expires_in": result.session.expires_in_seconds,
            "user": UserSummarySerializer(result.session.user).data,
        }
        response = Response(payload, status=status.HTTP_200_OK)
        if result.session.refresh_token:
            _set_refresh_cookie(response, result.session.refresh_token)
        return response


class RefreshTokenView(_AuthPublicAPIView):
    @extend_schema(
        request=None,
        responses={200: SessionResponseSerializer},
        tags=["Auth"],
    )
    def post(self, request):
        raw_cookie = request.COOKIES.get(settings.REFRESH_COOKIE_NAME, "")
        session = rotate_refresh_token(raw_cookie, ip_hash=get_client_ip_hash(request))
        return _session_response(session)


class LogoutView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={204: None}, tags=["Auth"])
    def post(self, request):
        raw_cookie = request.COOKIES.get(settings.REFRESH_COOKIE_NAME, "")
        logout_session(raw_cookie or None, user=request.user, ip_hash=get_client_ip_hash(request))
        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserSummarySerializer}, tags=["Auth"])
    def get(self, request):
        return Response(UserSummarySerializer(request.user).data, status=status.HTTP_200_OK)


class MfaEnrollView(APIView):
    permission_classes = [IsStaffOrAdmin]

    @extend_schema(request=None, responses={200: MfaEnrollResponseSerializer}, tags=["Auth"])
    def post(self, request):
        secret, provisioning_uri = enroll_mfa(request.user, ip_hash=get_client_ip_hash(request))
        return Response(
            {"secret": secret, "provisioning_uri": provisioning_uri},
            status=status.HTTP_200_OK,
        )


class MfaVerifyView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=MfaVerifySerializer,
        responses={200: MfaVerifyResponseSerializer},
        tags=["Auth"],
    )
    def post(self, request):
        serializer = MfaVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["code"]
        challenge_token = serializer.validated_data.get("mfa_challenge_token")
        ip_hash = get_client_ip_hash(request)

        if challenge_token:
            session = verify_mfa_login(challenge_token, code, ip_hash=ip_hash)
            return _session_response(session)

        if not request.user or not request.user.is_authenticated:
            raise AuthenticationFailed("Authentication required.", code="not_authenticated")

        if not IsStaffOrAdmin().has_permission(request, self):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Only hospital staff and platform admins may enable MFA.")

        verify_mfa_enrollment(request.user, code, ip_hash=ip_hash)
        return Response({"mfa_enabled": True}, status=status.HTTP_200_OK)


class AdminAuditLogListView(generics.ListAPIView):
    permission_classes = [IsPlatformAdmin]
    serializer_class = AuditLogSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("action", str, description="Filter by exact audit action name."),
            OpenApiParameter("hospital_id", str, description="Filter by hospital UUID."),
        ],
        tags=["Admin"],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = AuditLog.objects.all().order_by("-created_at", "-id")
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action.strip())
        hospital_id = self.request.query_params.get("hospital_id")
        if hospital_id:
            try:
                parsed_hospital = uuid.UUID(hospital_id.strip())
            except ValueError as exc:
                raise ValidationError({"hospital_id": "Must be a valid UUID."}) from exc
            qs = qs.filter(hospital_id=parsed_hospital)
        return qs
