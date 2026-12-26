"""Break-glass Django Admin registrations for City and Hospital."""

from django.contrib import admin

from apps.cities.models import City, Hospital


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = (
        "slug",
        "name_fr",
        "name_en",
        "timezone",
        "wave_radii_km",
        "daily_alert_cap",
        "is_active",
    )
    list_filter = ("is_active",)
    search_fields = ("slug", "name_fr", "name_en")


@admin.register(Hospital)
class HospitalAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "city",
        "facility_type",
        "status",
        "verified_at",
        "created_at",
    )
    list_filter = ("city", "facility_type", "status")
    search_fields = ("name", "address_text", "license_reference")
    readonly_fields = ("id", "verified_by", "verified_at", "created_at", "updated_at")
