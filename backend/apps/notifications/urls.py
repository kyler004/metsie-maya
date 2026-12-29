"""URL routes for donor Web Push subscription management."""

from django.urls import path

from apps.notifications.views import (
    DonorPushSubscriptionDeleteView,
    DonorPushSubscriptionListCreateView,
)

donor_push_urlpatterns = [
    path(
        "push-subscriptions/",
        DonorPushSubscriptionListCreateView.as_view(),
        name="donor-push-subscription-list",
    ),
    path(
        "push-subscriptions/<uuid:pk>/",
        DonorPushSubscriptionDeleteView.as_view(),
        name="donor-push-subscription-delete",
    ),
]
