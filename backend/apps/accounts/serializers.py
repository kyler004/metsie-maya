"""DRF serializers for authentication endpoints and admin audit-log listing."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import LocaleChoice, User
from apps.core.crypto import mask_email, mask_phone, normalize_email, normalize_phone_e164
from apps.core.models import AuditLog


class UserSummarySerializer(serializers.ModelSerializer):
    """Non-PII/masked representation of the authenticated user."""

    phone_masked = serializers.SerializerMethodField()
    email_masked = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "role",
            "hospital_id",
            "display_name",
            "preferred_locale",
            "mfa_enabled",
            "phone_masked",
            "email_masked",
            "created_at",
        ]
        read_only_fields = fields

    def get_phone_masked(self, obj: User) -> str | None:
        raw = obj.get_phone()
        return mask_phone(raw) if raw else None

    def get_email_masked(self, obj: User) -> str | None:
        raw = obj.get_email()
        return mask_email(raw) if raw else None


class OtpRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=32)
    locale = serializers.ChoiceField(choices=LocaleChoice.choices, default=LocaleChoice.FR)

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone_e164(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class OtpRequestResponseSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    expires_in = serializers.IntegerField()


class OtpVerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    phone = serializers.CharField(max_length=32)
    code = serializers.RegexField(regex=r"^\d{6}$")
    display_name = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    preferred_locale = serializers.ChoiceField(
        choices=LocaleChoice.choices, default=LocaleChoice.FR
    )

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone_e164(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class StaffLoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=256, trim_whitespace=False)

    def validate_email(self, value: str) -> str:
        try:
            return normalize_email(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class SessionResponseSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    expires_in = serializers.IntegerField()
    user = UserSummarySerializer()


class LoginResponseSerializer(serializers.Serializer):
    mfa_required = serializers.BooleanField()
    mfa_challenge_token = serializers.CharField(required=False, allow_null=True)
    access_token = serializers.CharField(required=False, allow_null=True)
    expires_in = serializers.IntegerField(required=False, allow_null=True)
    user = UserSummarySerializer(required=False, allow_null=True)


class MfaEnrollResponseSerializer(serializers.Serializer):
    secret = serializers.CharField()
    provisioning_uri = serializers.CharField()


class MfaVerifySerializer(serializers.Serializer):
    code = serializers.RegexField(regex=r"^\d{6}$")
    mfa_challenge_token = serializers.CharField(required=False, allow_blank=False)


class MfaVerifyResponseSerializer(serializers.Serializer):
    mfa_enabled = serializers.BooleanField(required=False)
    access_token = serializers.CharField(required=False)
    expires_in = serializers.IntegerField(required=False)
    user = UserSummarySerializer(required=False)


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor_id",
            "actor_role",
            "hospital_id",
            "action",
            "target_type",
            "target_id",
            "metadata_json",
            "ip_hash",
            "correlation_id",
            "created_at",
        ]
        read_only_fields = fields
