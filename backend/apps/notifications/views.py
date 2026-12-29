"""DRF views for donor Web Push subscription registration, listing, and deletion."""

from __future__ import annotations

import uuid

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsDonor
from apps.core.ratelimit import get_client_ip_hash
from apps.notifications.models import PushSubscription
from apps.notifications.serializers import (
    PushSubscriptionCreateSerializer,
    PushSubscriptionSerializer,
)
from apps.notifications.services import (
    delete_push_subscription,
    register_push_subscription,
)


class DonorPushSubscriptionListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsDonor]
    serializer_class = PushSubscriptionSerializer

    def get_queryset(self):
        return PushSubscription.objects.filter(user=self.request.user).order_by(
            "-created_at", "-id"
        )

    @extend_schema(tags=["Donor"])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=PushSubscriptionCreateSerializer,
        responses={201: PushSubscriptionSerializer},
        tags=["Donor"],
    )
    def post(self, request, *args, **kwargs):
        serializer = PushSubscriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sub = register_push_subscription(
            request.user,
            endpoint=data["endpoint"],
            p256dh=data["p256dh"],
            auth=data["auth"],
            user_agent_short=data.get("user_agent_short", ""),
            ip_hash=get_client_ip_hash(request),
        )
        return Response(
            PushSubscriptionSerializer(sub).data,
            status=status.HTTP_201_CREATED,
        )


class DonorPushSubscriptionDeleteView(APIView):
    permission_classes = [IsDonor]

    @extend_schema(request=None, responses={204: None}, tags=["Donor"])
    def delete(self, request, pk: uuid.UUID):
        delete_push_subscription(
            request.user,
            pk,
            ip_hash=get_client_ip_hash(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
