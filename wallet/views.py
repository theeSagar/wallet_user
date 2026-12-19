from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsUserRole

from . import services
from .models import RechargeTransaction, Wallet
from .serializers import (
    RechargeCallbackSerializer,
    RechargeCreateSerializer,
    RechargeTransactionSerializer,
    WalletSerializer,
)


class WalletView(APIView):
    permission_classes = [IsUserRole]

    def get(self, request):
        wallet = Wallet.objects.get(user=request.user)
        return Response(WalletSerializer(wallet).data)


class RechargeCreateView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request):
        serializer = RechargeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        recharge = services.create_recharge(request.user, serializer.validated_data["amount"])
        return Response(RechargeTransactionSerializer(recharge).data, status=status.HTTP_201_CREATED)


class RechargeCallbackView(APIView):
    # Mock payment-gateway webhook: the gateway has no user token
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RechargeCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            recharge, processed_now = services.process_recharge_callback(
                serializer.validated_data["reference"],
                serializer.validated_data["status"],
            )
        except RechargeTransaction.DoesNotExist:
            return Response({"detail": "Recharge not found."}, status=status.HTTP_404_NOT_FOUND)

        message = "Callback processed." if processed_now else "Callback already processed earlier. Nothing changed."
        return Response({"message": message, "recharge": RechargeTransactionSerializer(recharge).data})
