"""DRF serializers for the donor alert inbox and accept/decline responses."""

from __future__ import annotations

from rest_framework import serializers

from apps.matching.models import DonationAlert


class DonorAlertSerializer(serializers.ModelSerializer):
    request_id = serializers.UUIDField(read_only=True)
    wave_number = serializers.IntegerField(source="wave.wave_number", read_only=True)
    hospital_id = serializers.UUIDField(source="request.hospital_id", read_only=True)
    hospital_name = serializers.CharField(source="request.hospital.name", read_only=True)
    hospital_address = serializers.CharField(
        source="request.hospital.address_text",
        read_only=True,
    )
    blood_group_needed = serializers.CharField(
        source="request.blood_group_needed",
        read_only=True,
    )
    urgency = serializers.CharField(source="request.urgency", read_only=True)
    request_status = serializers.CharField(source="request.status", read_only=True)
    ward_bed_ref = serializers.CharField(source="request.ward_bed_ref", read_only=True)
    notes_public = serializers.CharField(source="request.notes_public", read_only=True)
    request_expires_at = serializers.DateTimeField(source="request.expires_at", read_only=True)

    class Meta:
        model = DonationAlert
        fields = (
            "id",
            "request_id",
            "wave_number",
            "hospital_id",
            "hospital_name",
            "hospital_address",
            "blood_group_needed",
            "urgency",
            "request_status",
            "ward_bed_ref",
            "notes_public",
            "distance_band",
            "primary_channel",
            "response_status",
            "sent_at",
            "read_at",
            "responded_at",
            "cancellation_sent_at",
            "request_expires_at",
        )
        read_only_fields = fields


class DonorAlertAcceptSerializer(serializers.Serializer):
    self_check_confirmed = serializers.BooleanField()
