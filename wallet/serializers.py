from decimal import Decimal

from rest_framework import serializers

from .models import RechargeTransaction, Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ["balance", "updated_at"]


class RechargeCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1.00"))


class RechargeCallbackSerializer(serializers.Serializer):
    reference = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=[RechargeTransaction.STATUS_SUCCESS, RechargeTransaction.STATUS_FAILED]
    )


class RechargeTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RechargeTransaction
        fields = ["id", "amount", "reference", "status", "created_at"]
