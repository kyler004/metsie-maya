"""URL routes for family tickets, hospital console requests, and donor pledges/donations."""

from django.urls import path

from apps.requests.views import (
    DonorDonationListView,
    DonorPledgeCancelView,
    DonorPledgeCreateView,
    DonorPledgeListView,
    FamilyOtpRequestView,
    FamilyOtpVerifyView,
    FamilyTicketCreateView,
    FamilyTicketTrackView,
    HospitalDeferPledgeView,
    HospitalQueueListView,
    HospitalRequestCheckinView,
    HospitalRequestCloseView,
    HospitalRequestDetailView,
    HospitalRequestExtendView,
    HospitalRequestFulfillView,
    HospitalRequestListCreateView,
    HospitalSummaryView,
    HospitalTicketApproveView,
    HospitalTicketRejectView,
)

family_urlpatterns = [
    path("tickets/otp/request/", FamilyOtpRequestView.as_view(), name="family-otp-request"),
    path("tickets/otp/verify/", FamilyOtpVerifyView.as_view(), name="family-otp-verify"),
    path("tickets/", FamilyTicketCreateView.as_view(), name="family-ticket-create"),
    path("tickets/track/<str:token>/", FamilyTicketTrackView.as_view(), name="family-ticket-track"),
]

hospital_urlpatterns = [
    path("summary/", HospitalSummaryView.as_view(), name="hospital-summary"),
    path("queue/", HospitalQueueListView.as_view(), name="hospital-queue"),
    path("queue/<uuid:pk>/approve/", HospitalTicketApproveView.as_view(), name="hospital-approve"),
    path("queue/<uuid:pk>/reject/", HospitalTicketRejectView.as_view(), name="hospital-reject"),
    path("requests/", HospitalRequestListCreateView.as_view(), name="hospital-requests"),
    path(
        "requests/<uuid:pk>/", HospitalRequestDetailView.as_view(), name="hospital-request-detail"
    ),
    path(
        "requests/<uuid:pk>/checkin/",
        HospitalRequestCheckinView.as_view(),
        name="hospital-request-checkin",
    ),
    path(
        "requests/<uuid:pk>/defer-pledge/",
        HospitalDeferPledgeView.as_view(),
        name="hospital-request-defer-pledge",
    ),
    path(
        "requests/<uuid:pk>/extend/",
        HospitalRequestExtendView.as_view(),
        name="hospital-request-extend",
    ),
    path(
        "requests/<uuid:pk>/fulfill/",
        HospitalRequestFulfillView.as_view(),
        name="hospital-request-fulfill",
    ),
    path(
        "requests/<uuid:pk>/close/",
        HospitalRequestCloseView.as_view(),
        name="hospital-request-close",
    ),
]

donor_request_urlpatterns = [
    path("requests/<uuid:pk>/pledge/", DonorPledgeCreateView.as_view(), name="donor-pledge-create"),
    path("pledges/", DonorPledgeListView.as_view(), name="donor-pledge-list"),
    path("pledges/<uuid:pk>/cancel/", DonorPledgeCancelView.as_view(), name="donor-pledge-cancel"),
    path("donations/", DonorDonationListView.as_view(), name="donor-donation-list"),
]
