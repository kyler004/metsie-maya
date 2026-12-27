"""URL routes for donor alert inbox, acceptance, and decline endpoints."""

from django.urls import path

from apps.matching.views import (
    DonorAlertAcceptView,
    DonorAlertDeclineView,
    DonorAlertListView,
)

donor_alert_urlpatterns = [
    path("alerts/", DonorAlertListView.as_view(), name="donor-alert-list"),
    path("alerts/<uuid:pk>/accept/", DonorAlertAcceptView.as_view(), name="donor-alert-accept"),
    path("alerts/<uuid:pk>/decline/", DonorAlertDeclineView.as_view(), name="donor-alert-decline"),
]
