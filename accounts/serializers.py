from rest_framework import serializers

from .models import User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=6)

    class Meta:
        model = User
        fields = ["id", "username", "password", "role", "per_minute_rate"]

    def validate(self, data):
        if data.get("role") == User.ROLE_PROVIDER and data.get("per_minute_rate", 0) <= 0:
            raise serializers.ValidationError(
                {"per_minute_rate": "A provider must have a per-minute rate greater than 0."}
            )
        return data

    def create(self, validated_data):
        # create_user() hashes the password for us
        return User.objects.create_user(**validated_data)


class ProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "per_minute_rate"]
