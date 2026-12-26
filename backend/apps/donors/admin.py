"""Break-glass Django Admin registration for DonorProfile (hiding private coordinates)."""

from django.contrib import admin

from apps.donors.models import DonorProfile


@admin.register(DonorProfile)
class DonorProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "city",
        "blood_group",
        "blood_group_status",
        "is_available",
        "next_eligible_at",
        "consented_at",
    )
    list_filter = ("city", "blood_group", "blood_group_status", "is_available")
    exclude = ("location_home", "location_work")
    readonly_fields = ("user", "created_at", "updated_at", "consented_at", "location_updated_at")
