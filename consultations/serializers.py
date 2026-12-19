from rest_framework import serializers

from .models import ConsultationSession


class ConsultationSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsultationSession
        fields = [
            "id", "user", "provider", "status", "per_minute_cost",
            "started_at", "ended_at", "billed_minutes", "total_billed",
            "talk_time_seconds", "ended_by", "end_reason", "created_at",
        ]
        read_only_fields = fields


class AssignSessionSerializer(serializers.Serializer):
    provider_id = serializers.IntegerField()
