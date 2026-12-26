"""URL routes for donor onboarding, profile, privacy, export, and account erasure."""

from django.urls import path

from apps.donors.views import (
    DonorAvailabilityView,
    DonorErasureView,
    DonorExportView,
    DonorLocationView,
    DonorProfileView,
)

donor_urlpatterns = [
    path("profile/", DonorProfileView.as_view(), name="donor-profile"),
    path("availability/", DonorAvailabilityView.as_view(), name="donor-availability"),
    path("location/", DonorLocationView.as_view(), name="donor-location"),
    path("export/", DonorExportView.as_view(), name="donor-export"),
    path("me/", DonorErasureView.as_view(), name="donor-erasure"),
]
