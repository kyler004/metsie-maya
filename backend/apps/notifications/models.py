"""Encrypted Web Push subscription storage for Metsié-Maya donors."""

from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from django.db import models

from apps.core.crypto import decrypt_value

AAD_ENDPOINT = "push_subscriptions.endpoint"
AAD_P256DH = "push_subscriptions.p256dh"
AAD_AUTH = "push_subscriptions.auth"


class PushSubscription(models.Model):
    """Per-device encrypted Web Push subscription linked to a donor user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="push_subscriptions",
        db_index=False,
    )
    endpoint_hash = models.CharField(max_length=64, unique=True)
    endpoint_enc = models.TextField()
    p256dh_enc = models.TextField()
    auth_enc = models.TextField()
    user_agent_short = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "push_subscriptions"
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="idx_push_subs_user_created",
            ),
        ]

    def get_endpoint(self) -> str:
        return decrypt_value(self.endpoint_enc, aad=AAD_ENDPOINT)

    def get_p256dh(self) -> str:
        return decrypt_value(self.p256dh_enc, aad=AAD_P256DH)

    def get_auth(self) -> str:
        return decrypt_value(self.auth_enc, aad=AAD_AUTH)

    def to_subscription_info(self) -> dict[str, Any]:
        """Return the Web Push subscription dict expected by pywebpush."""
        return {
            "endpoint": self.get_endpoint(),
            "keys": {
                "p256dh": self.get_p256dh(),
                "auth": self.get_auth(),
            },
        }

    def __str__(self) -> str:
        return f"PushSubscription({self.user_id}, {self.endpoint_hash[:8]})"
