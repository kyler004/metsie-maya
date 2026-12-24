"""URL routes for authentication and admin audit-log endpoints."""

from django.urls import path

from apps.accounts.views import (
    AdminAuditLogListView,
    LogoutView,
    MeView,
    MfaEnrollView,
    MfaVerifyView,
    OtpRequestView,
    OtpVerifyView,
    RefreshTokenView,
    StaffLoginView,
)

auth_urlpatterns = [
    path("otp/request/", OtpRequestView.as_view(), name="auth-otp-request"),
    path("otp/verify/", OtpVerifyView.as_view(), name="auth-otp-verify"),
    path("login/", StaffLoginView.as_view(), name="auth-login"),
    path("refresh/", RefreshTokenView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("mfa/enroll/", MfaEnrollView.as_view(), name="auth-mfa-enroll"),
    path("mfa/verify/", MfaVerifyView.as_view(), name="auth-mfa-verify"),
]

admin_urlpatterns = [
    path("audit-logs/", AdminAuditLogListView.as_view(), name="admin-audit-logs"),
]
