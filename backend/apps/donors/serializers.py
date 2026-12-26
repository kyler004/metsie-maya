"""DRF serializers for donor profile, availability, snapped coordinates, and data export."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import LocaleChoice
from apps.cities.models import City
from apps.donors.eligibility import (
    MAX_CUSTOM_COOLDOWN_DAYS,
    effective_cooldown_days,
    evaluate_alert_eligibility,
    local_today,
)
from apps.donors.geo import PRIVACY_GRID_RESOLUTION_M
from apps.donors.models import BloodGroup, DonorProfile, SexForCooldown


class DonorProfileSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    preferred_locale = serializers.CharField(source="user.preferred_locale", read_only=True)
    city_id = serializers.UUIDField(read_only=True, allow_null=True)
    city_slug = serializers.SerializerMethodField()
    effective_cooldown_days = serializers.SerializerMethodField()
    is_eligible_now = serializers.SerializerMethodField()
    days_until_eligible = serializers.SerializerMethodField()
    eligible_for_urgent_alerts = serializers.SerializerMethodField()
    ineligibility_reasons = serializers.SerializerMethodField()
    home_lat = serializers.SerializerMethodField()
    home_lng = serializers.SerializerMethodField()
    work_lat = serializers.SerializerMethodField()
    work_lng = serializers.SerializerMethodField()
    grid_resolution_m = serializers.SerializerMethodField()

    class Meta:
        model = DonorProfile
        fields = [
            "user_id",
            "display_name",
            "preferred_locale",
            "city_id",
            "city_slug",
            "blood_group",
            "blood_group_status",
            "sex_for_cooldown",
            "custom_cooldown_days",
            "effective_cooldown_days",
            "last_donation_at",
            "eligible_after",
            "next_eligible_at",
            "is_eligible_now",
            "days_until_eligible",
            "is_available",
            "eligible_for_urgent_alerts",
            "ineligibility_reasons",
            "home_lat",
            "home_lng",
            "work_lat",
            "work_lng",
            "grid_resolution_m",
            "location_updated_at",
            "push_opt_in",
            "sms_opt_in",
            "consent_version",
            "consented_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _eligibility(self, obj: DonorProfile) -> tuple[bool, list[str]]:
        cached = getattr(obj, "_cached_eligibility", None)
        if cached is None:
            cached = evaluate_alert_eligibility(obj)
            obj._cached_eligibility = cached
        return cached

    def get_city_slug(self, obj: DonorProfile) -> str | None:
        return obj.city.slug if obj.city else None

    def get_effective_cooldown_days(self, obj: DonorProfile) -> int:
        return effective_cooldown_days(
            obj.sex_for_cooldown,
            obj.custom_cooldown_days,
            city=obj.city,
        )

    def get_is_eligible_now(self, obj: DonorProfile) -> bool:
        if obj.next_eligible_at is None:
            return True
        return obj.next_eligible_at <= local_today(obj.city)

    def get_days_until_eligible(self, obj: DonorProfile) -> int:
        if obj.next_eligible_at is None:
            return 0
        delta = (obj.next_eligible_at - local_today(obj.city)).days
        return max(0, delta)

    def get_eligible_for_urgent_alerts(self, obj: DonorProfile) -> bool:
        return self._eligibility(obj)[0]

    def get_ineligibility_reasons(self, obj: DonorProfile) -> list[str]:
        return self._eligibility(obj)[1]

    def get_home_lat(self, obj: DonorProfile) -> float | None:
        return round(float(obj.location_home.y), 6) if obj.location_home else None

    def get_home_lng(self, obj: DonorProfile) -> float | None:
        return round(float(obj.location_home.x), 6) if obj.location_home else None

    def get_work_lat(self, obj: DonorProfile) -> float | None:
        return round(float(obj.location_work.y), 6) if obj.location_work else None

    def get_work_lng(self, obj: DonorProfile) -> float | None:
        return round(float(obj.location_work.x), 6) if obj.location_work else None

    def get_grid_resolution_m(self, _obj: DonorProfile) -> int:
        return PRIVACY_GRID_RESOLUTION_M


class DonorProfileUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    preferred_locale = serializers.ChoiceField(choices=LocaleChoice.choices, required=False)
    city_id = serializers.PrimaryKeyRelatedField(
        queryset=City.objects.filter(is_active=True),
        source="city",
        required=False,
    )
    city_slug = serializers.SlugField(max_length=64, required=False)
    blood_group = serializers.ChoiceField(choices=BloodGroup.choices, required=False)
    sex_for_cooldown = serializers.ChoiceField(choices=SexForCooldown.choices, required=False)
    custom_cooldown_days = serializers.IntegerField(
        min_value=1,
        max_value=MAX_CUSTOM_COOLDOWN_DAYS,
        required=False,
        allow_null=True,
    )
    last_donation_at = serializers.DateField(required=False, allow_null=True)
    eligible_after = serializers.DateField(required=False, allow_null=True)
    push_opt_in = serializers.BooleanField(required=False)
    sms_opt_in = serializers.BooleanField(required=False)
    consent_version = serializers.CharField(max_length=32, required=False, allow_blank=False)

    def validate(self, attrs: dict) -> dict:
        if "city" in attrs and "city_slug" in attrs:
            raise serializers.ValidationError("Provide either city_id or city_slug, not both.")
        city_slug = attrs.pop("city_slug", None)
        if city_slug is not None:
            city = City.objects.filter(slug=city_slug.strip().lower(), is_active=True).first()
            if city is None:
                raise serializers.ValidationError({"city_slug": "Active city not found."})
            attrs["city"] = city
        return attrs


class DonorAvailabilitySerializer(serializers.Serializer):
    is_available = serializers.BooleanField()


class DonorLocationUpdateSerializer(serializers.Serializer):
    home_lat = serializers.FloatField(min_value=-90.0, max_value=90.0, required=False)
    home_lng = serializers.FloatField(min_value=-180.0, max_value=180.0, required=False)
    work_lat = serializers.FloatField(min_value=-90.0, max_value=90.0, required=False)
    work_lng = serializers.FloatField(min_value=-180.0, max_value=180.0, required=False)
    clear_work = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        has_home_lat = "home_lat" in attrs
        has_home_lng = "home_lng" in attrs
        if has_home_lat != has_home_lng:
            raise serializers.ValidationError("home_lat and home_lng must be provided together.")

        has_work_lat = "work_lat" in attrs
        has_work_lng = "work_lng" in attrs
        if has_work_lat != has_work_lng:
            raise serializers.ValidationError("work_lat and work_lng must be provided together.")

        clear_work = bool(attrs.get("clear_work", False))
        if clear_work and has_work_lat:
            raise serializers.ValidationError(
                "Cannot combine clear_work=true with work_lat/work_lng."
            )

        if not (has_home_lat or has_work_lat or clear_work):
            raise serializers.ValidationError(
                "Provide home coordinates, work coordinates, or clear_work=true."
            )
        return attrs


class DonorExportSerializer(serializers.Serializer):
    schema_version = serializers.CharField()
    exported_at = serializers.CharField()
    account = serializers.DictField()
    profile = serializers.DictField()
    alerts = serializers.ListField(child=serializers.DictField())
    pledges = serializers.ListField(child=serializers.DictField())
    donations = serializers.ListField(child=serializers.DictField())
