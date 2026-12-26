"""DRF serializers for public city/hospital reference data and admin management."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from apps.cities.models import City, FacilityType, Hospital


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise serializers.ValidationError("Must be a valid IANA timezone.") from exc
    return value


def _validate_wave_radii(values: list[int]) -> list[int]:
    if not (1 <= len(values) <= 6):
        raise serializers.ValidationError("Provide between 1 and 6 wave radii.")
    for idx, radius in enumerate(values):
        if not (1 <= radius <= 200):
            raise serializers.ValidationError("Each wave radius must be between 1 and 200 km.")
        if idx > 0 and radius <= values[idx - 1]:
            raise serializers.ValidationError("Wave radii must be strictly increasing.")
    return values


class PublicCitySerializer(serializers.ModelSerializer):
    center_lat = serializers.SerializerMethodField()
    center_lng = serializers.SerializerMethodField()

    class Meta:
        model = City
        fields = [
            "id",
            "slug",
            "name_fr",
            "name_en",
            "timezone",
            "center_lat",
            "center_lng",
            "wave_radii_km",
            "wave_interval_minutes",
            "default_pledge_multiplier",
            "cooldown_male_days",
            "cooldown_female_days",
            "cooldown_unspecified_days",
            "daily_alert_cap",
        ]
        read_only_fields = fields

    def get_center_lat(self, obj: City) -> float:
        return round(float(obj.center_point.y), 6)

    def get_center_lng(self, obj: City) -> float:
        return round(float(obj.center_point.x), 6)


class AdminCitySerializer(serializers.ModelSerializer):
    center_lat = serializers.FloatField(min_value=-90.0, max_value=90.0, required=True)
    center_lng = serializers.FloatField(min_value=-180.0, max_value=180.0, required=True)
    wave_radii_km = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=200),
        required=False,
    )

    class Meta:
        model = City
        fields = [
            "id",
            "slug",
            "name_fr",
            "name_en",
            "timezone",
            "center_lat",
            "center_lng",
            "wave_radii_km",
            "wave_interval_minutes",
            "default_pledge_multiplier",
            "cooldown_male_days",
            "cooldown_female_days",
            "cooldown_unspecified_days",
            "daily_alert_cap",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_timezone(self, value: str) -> str:
        return _validate_timezone(value)

    def validate_wave_radii_km(self, value: list[int]) -> list[int]:
        return _validate_wave_radii(value)

    def validate_wave_interval_minutes(self, value: int) -> int:
        if value < 1:
            raise serializers.ValidationError("Must be at least 1 minute.")
        return value

    def validate_default_pledge_multiplier(self, value: int) -> int:
        if value < 1:
            raise serializers.ValidationError("Must be at least 1.")
        return value

    def validate_daily_alert_cap(self, value: int) -> int:
        if value < 1:
            raise serializers.ValidationError("Must be at least 1.")
        return value

    def to_representation(self, instance: City) -> dict:
        return {
            "id": str(instance.id),
            "slug": instance.slug,
            "name_fr": instance.name_fr,
            "name_en": instance.name_en,
            "timezone": instance.timezone,
            "center_lat": round(float(instance.center_point.y), 6),
            "center_lng": round(float(instance.center_point.x), 6),
            "wave_radii_km": list(instance.wave_radii_km),
            "wave_interval_minutes": instance.wave_interval_minutes,
            "default_pledge_multiplier": instance.default_pledge_multiplier,
            "cooldown_male_days": instance.cooldown_male_days,
            "cooldown_female_days": instance.cooldown_female_days,
            "cooldown_unspecified_days": instance.cooldown_unspecified_days,
            "daily_alert_cap": instance.daily_alert_cap,
            "is_active": instance.is_active,
            "created_at": instance.created_at.isoformat(),
            "updated_at": instance.updated_at.isoformat(),
        }


class PublicHospitalSerializer(serializers.ModelSerializer):
    """Minimal public representation of verified hospitals (no internal admin fields)."""

    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()

    class Meta:
        model = Hospital
        fields = [
            "id",
            "name",
            "facility_type",
            "address_text",
            "public_phone",
            "lat",
            "lng",
        ]
        read_only_fields = fields

    def get_lat(self, obj: Hospital) -> float:
        return round(float(obj.location.y), 6)

    def get_lng(self, obj: Hospital) -> float:
        return round(float(obj.location.x), 6)


class AdminHospitalSerializer(serializers.ModelSerializer):
    city_id = serializers.UUIDField(read_only=True)
    city_slug = serializers.CharField(source="city.slug", read_only=True)
    verified_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()

    class Meta:
        model = Hospital
        fields = [
            "id",
            "city_id",
            "city_slug",
            "name",
            "facility_type",
            "status",
            "address_text",
            "public_phone",
            "license_reference",
            "lat",
            "lng",
            "verified_by_id",
            "verified_at",
            "suspension_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_lat(self, obj: Hospital) -> float:
        return round(float(obj.location.y), 6)

    def get_lng(self, obj: Hospital) -> float:
        return round(float(obj.location.x), 6)


class AdminHospitalCreateSerializer(serializers.Serializer):
    city_id = serializers.PrimaryKeyRelatedField(
        queryset=City.objects.all(),
        source="city",
    )
    name = serializers.CharField(max_length=160)
    facility_type = serializers.ChoiceField(
        choices=FacilityType.choices,
        default=FacilityType.HOSPITAL,
    )
    address_text = serializers.CharField(max_length=255)
    public_phone = serializers.CharField(
        max_length=32, required=False, allow_blank=True, default=""
    )
    license_reference = serializers.CharField(
        max_length=120,
        required=False,
        allow_blank=True,
        default="",
    )
    lat = serializers.FloatField(min_value=-90.0, max_value=90.0)
    lng = serializers.FloatField(min_value=-180.0, max_value=180.0)


class HospitalSuspendSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")


class AdminSummarySerializer(serializers.Serializer):
    cities_active = serializers.IntegerField()
    cities_total = serializers.IntegerField()
    hospitals_verified = serializers.IntegerField()
    hospitals_pending = serializers.IntegerField()
    hospitals_suspended = serializers.IntegerField()
    users_donors = serializers.IntegerField()
    users_hospital_staff = serializers.IntegerField()
    donors_available = serializers.IntegerField()
