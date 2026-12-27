"""Break-glass Django Admin registration for request domain (hiding encrypted/hashed secrets)."""

from django.contrib import admin

from apps.requests.models import BloodRequest, Donation, DonorPledge


@admin.register(BloodRequest)
class BloodRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "hospital",
        "source",
        "status",
        "urgency",
        "blood_group_needed",
        "units_needed",
        "active_pledge_count",
        "completed_donation_count",
        "expires_at",
    )
    list_filter = ("source", "status", "urgency", "blood_group_needed", "city")
    exclude = ("family_phone_enc", "family_phone_bidx", "tracking_token_hash")
    readonly_fields = ("id", "created_at", "updated_at", "approved_at", "closed_at")


@admin.register(DonorPledge)
class DonorPledgeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "request",
        "donor_alias",
        "blood_group_snapshot",
        "distance_band",
        "status",
        "created_at",
    )
    list_filter = ("status", "blood_group_snapshot")
    exclude = ("checkin_code_hash",)
    readonly_fields = (
        "id",
        "self_check_confirmed_at",
        "completed_at",
        "created_at",
        "updated_at",
    )


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ("id", "hospital", "blood_group_at_donation", "donated_at", "created_at")
    list_filter = ("blood_group_at_donation", "hospital")
    readonly_fields = ("id", "created_at")
