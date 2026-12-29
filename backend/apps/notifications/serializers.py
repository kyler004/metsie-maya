"""DRF serializers for encrypted donor Web Push subscription management."""

from __future__ import annotations

from rest_framework import serializers

from apps.notifications.models import PushSubscription


class PushSubscriptionCreateSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1024)
    p256dh = serializers.CharField(max_length=256)
    auth = serializers.CharField(max_length=128)
    user_agent_short = serializers.CharField(
        max_length=120,
        required=False,
        allow_blank=True,
        default="",
    )


class PushSubscriptionSerializer(serializers.ModelSerializer):
    """Privacy-safe push subscription summary (never returns endpoint URL or key material)."""

    class Meta:
        model = PushSubscription
        fields = ("id", "user_agent_short", "created_at", "updated_at")
        read_only_fields = fields
