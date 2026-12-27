"""Break-glass Django Admin registration for AlertWave and DonationAlert."""

from django.contrib import admin

from apps.matching.models import AlertWave, DonationAlert


@admin.register(AlertWave)
class AlertWaveAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "request",
        "wave_number",
        "radius_km",
        "match_mode",
        "status",
        "matched_count",
        "dispatched_count",
        "started_at",
        "finished_at",
    )
    list_filter = ("status", "match_mode", "wave_number")
    readonly_fields = ("id", "started_at", "finished_at", "created_at", "updated_at")


@admin.register(DonationAlert)
class DonationAlertAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "request",
        "wave",
        "distance_band",
        "primary_channel",
        "push_status",
        "sms_status",
        "response_status",
        "sent_at",
        "cancellation_sent_at",
    )
    list_filter = ("primary_channel", "push_status", "sms_status", "response_status")
    readonly_fields = (
        "id",
        "sent_at",
        "read_at",
        "responded_at",
        "cancellation_sent_at",
        "created_at",
    )
