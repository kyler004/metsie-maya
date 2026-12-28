"""Break-glass Django Admin registration for PushSubscription (hiding encrypted secrets)."""

from django.contrib import admin

from apps.notifications.models import PushSubscription


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "user_agent_short", "created_at", "updated_at")
    exclude = ("endpoint_hash", "endpoint_enc", "p256dh_enc", "auth_enc")
    readonly_fields = ("id", "user", "created_at", "updated_at")
