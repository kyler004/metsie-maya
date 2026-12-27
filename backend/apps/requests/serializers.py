"""DRF serializers for family tickets, hospital requests, pledges, check-in, and donations."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import LocaleChoice
from apps.core.crypto import normalize_phone_e164
from apps.requests.models import (
    BloodRequest,
    Donation,
    DonorPledge,
    RequestUrgency,
    RequiredBloodGroup,
)


class FamilyOtpRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=32)
    locale = serializers.ChoiceField(choices=LocaleChoice.choices, default=LocaleChoice.FR)

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone_e164(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class FamilyOtpRequestResponseSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    expires_in = serializers.IntegerField()


class FamilyOtpVerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    phone = serializers.CharField(max_length=32)
    code = serializers.RegexField(regex=r"^\d{6}$")

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone_e164(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class FamilyOtpVerifyResponseSerializer(serializers.Serializer):
    family_submit_token = serializers.CharField()
    expires_in = serializers.IntegerField()


class FamilyTicketCreateSerializer(serializers.Serializer):
    family_submit_token = serializers.CharField()
    phone = serializers.CharField(max_length=32)
    hospital_id = serializers.UUIDField()
    blood_group_needed = serializers.ChoiceField(choices=RequiredBloodGroup.choices)
    units_needed = serializers.IntegerField(min_value=1, max_value=20)
    urgency = serializers.ChoiceField(choices=RequestUrgency.choices, default=RequestUrgency.URGENT)
    ward_bed_ref = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    notes_public = serializers.CharField(
        max_length=280, required=False, allow_blank=True, default=""
    )

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone_e164(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class FamilyTicketSubmittedSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    urgency = serializers.CharField()
    blood_group_needed = serializers.CharField()
    units_needed = serializers.IntegerField()
    target_pledge_count = serializers.IntegerField()
    hospital_id = serializers.UUIDField()
    hospital_name = serializers.CharField()
    tracking_token = serializers.CharField()
    tracking_path = serializers.CharField()
    expires_at = serializers.DateTimeField()
    created_at = serializers.DateTimeField()


class FamilyTicketTrackSerializer(serializers.ModelSerializer):
    hospital_name = serializers.CharField(source="hospital.name", read_only=True)
    city_slug = serializers.CharField(source="city.slug", read_only=True)

    class Meta:
        model = BloodRequest
        fields = (
            "id",
            "status",
            "urgency",
            "blood_group_needed",
            "units_needed",
            "target_pledge_count",
            "active_pledge_count",
            "completed_donation_count",
            "hospital_name",
            "city_slug",
            "rejection_reason",
            "current_wave_number",
            "current_radius_km",
            "expires_at",
            "closed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class HospitalSummarySerializer(serializers.Serializer):
    pending_approval_count = serializers.IntegerField()
    active_requests_count = serializers.IntegerField()
    paused_requests_count = serializers.IntegerField()
    fulfilled_requests_count = serializers.IntegerField()
    total_active_pledges = serializers.IntegerField()
    total_completed_donations = serializers.IntegerField()


class HospitalRequestCreateSerializer(serializers.Serializer):
    blood_group_needed = serializers.ChoiceField(choices=RequiredBloodGroup.choices)
    units_needed = serializers.IntegerField(min_value=1, max_value=20)
    urgency = serializers.ChoiceField(choices=RequestUrgency.choices, default=RequestUrgency.URGENT)
    require_isogroup_only = serializers.BooleanField(required=False, default=False)
    ward_bed_ref = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    notes_public = serializers.CharField(
        max_length=280, required=False, allow_blank=True, default=""
    )


class HospitalTicketApproveSerializer(serializers.Serializer):
    blood_group_needed = serializers.ChoiceField(choices=RequiredBloodGroup.choices, required=False)
    units_needed = serializers.IntegerField(min_value=1, max_value=20, required=False)
    urgency = serializers.ChoiceField(choices=RequestUrgency.choices, required=False)
    require_isogroup_only = serializers.BooleanField(required=False)
    ward_bed_ref = serializers.CharField(max_length=64, required=False, allow_blank=True)
    notes_public = serializers.CharField(max_length=280, required=False, allow_blank=True)


class HospitalTicketRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=240)


class HospitalRequestExtendSerializer(serializers.Serializer):
    extend_hours = serializers.IntegerField(min_value=1, max_value=72)


class HospitalPledgeSummarySerializer(serializers.ModelSerializer):
    """Privacy-safe pledge summary for hospital consoles (zero phones, emails, or coordinates)."""

    class Meta:
        model = DonorPledge
        fields = (
            "id",
            "donor_alias",
            "blood_group_snapshot",
            "blood_group_status_snapshot",
            "distance_band",
            "status",
            "self_check_confirmed_at",
            "completed_at",
            "created_at",
        )
        read_only_fields = fields


class HospitalRequestSerializer(serializers.ModelSerializer):
    city_slug = serializers.CharField(source="city.slug", read_only=True)
    hospital_id = serializers.UUIDField(read_only=True)
    approved_by_staff_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = BloodRequest
        fields = (
            "id",
            "city_slug",
            "hospital_id",
            "source",
            "status",
            "urgency",
            "blood_group_needed",
            "units_needed",
            "target_pledge_count",
            "require_isogroup_only",
            "ward_bed_ref",
            "notes_public",
            "approved_by_staff_id",
            "approved_at",
            "rejection_reason",
            "current_wave_number",
            "current_radius_km",
            "next_wave_at",
            "expires_at",
            "closed_at",
            "active_pledge_count",
            "completed_donation_count",
            "alerts_sent_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class HospitalRequestDetailSerializer(HospitalRequestSerializer):
    pledges = HospitalPledgeSummarySerializer(many=True, read_only=True)

    class Meta(HospitalRequestSerializer.Meta):
        fields = (*HospitalRequestSerializer.Meta.fields, "pledges")
        read_only_fields = fields


class HospitalCheckinSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=80)
    verified_blood_group = serializers.ChoiceField(
        choices=RequiredBloodGroup.choices,
        required=False,
        allow_null=True,
    )


class HospitalCheckinResponseSerializer(serializers.Serializer):
    donation_id = serializers.UUIDField()
    pledge_id = serializers.UUIDField()
    request_id = serializers.UUIDField()
    request_status = serializers.CharField()
    blood_group_at_donation = serializers.CharField()
    donated_at = serializers.DateField()
    active_pledge_count = serializers.IntegerField()
    completed_donation_count = serializers.IntegerField()


class HospitalDeferPledgeSerializer(serializers.Serializer):
    pledge_id = serializers.UUIDField()
    eligible_after = serializers.DateField(required=False, allow_null=True, default=None)


class HospitalDeferPledgeResponseSerializer(serializers.Serializer):
    pledge_id = serializers.UUIDField()
    pledge_status = serializers.CharField()
    request_id = serializers.UUIDField()
    request_status = serializers.CharField()
    active_pledge_count = serializers.IntegerField()


class DonorPledgeCreateSerializer(serializers.Serializer):
    self_check_confirmed = serializers.BooleanField()


class DonorPledgeSerializer(serializers.ModelSerializer):
    request_id = serializers.UUIDField(read_only=True)
    hospital_id = serializers.UUIDField(source="request.hospital_id", read_only=True)
    hospital_name = serializers.CharField(source="request.hospital.name", read_only=True)
    hospital_address = serializers.CharField(source="request.hospital.address_text", read_only=True)
    blood_group_needed = serializers.CharField(source="request.blood_group_needed", read_only=True)
    urgency = serializers.CharField(source="request.urgency", read_only=True)
    request_status = serializers.CharField(source="request.status", read_only=True)

    class Meta:
        model = DonorPledge
        fields = (
            "id",
            "request_id",
            "hospital_id",
            "hospital_name",
            "hospital_address",
            "blood_group_needed",
            "urgency",
            "request_status",
            "distance_band",
            "status",
            "checkin_expires_at",
            "self_check_confirmed_at",
            "completed_at",
            "created_at",
        )
        read_only_fields = fields


class DonorPledgeCreatedSerializer(DonorPledgeSerializer):
    checkin_code = serializers.CharField(read_only=True)
    qr_payload = serializers.CharField(read_only=True)

    class Meta(DonorPledgeSerializer.Meta):
        fields = (*DonorPledgeSerializer.Meta.fields, "checkin_code", "qr_payload")
        read_only_fields = fields


class DonorDonationSerializer(serializers.ModelSerializer):
    hospital_id = serializers.UUIDField(read_only=True)
    hospital_name = serializers.CharField(source="hospital.name", read_only=True)
    request_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Donation
        fields = (
            "id",
            "hospital_id",
            "hospital_name",
            "request_id",
            "blood_group_at_donation",
            "donated_at",
            "created_at",
        )
        read_only_fields = fields
