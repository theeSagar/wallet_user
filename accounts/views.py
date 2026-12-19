from django.db import transaction
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from wallet.models import Wallet

from .models import User
from .serializers import ProviderSerializer, RegisterSerializer


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            user = serializer.save()
            # Every USER gets an empty wallet at sign-up
            if user.role == User.ROLE_USER:
                Wallet.objects.create(user=user)
            token = Token.objects.create(user=user)

        return Response(
            {"user": serializer.data, "token": token.key},
            status=status.HTTP_201_CREATED,
        )


class ProviderListView(APIView):
    def get(self, request):
        providers = User.objects.filter(role=User.ROLE_PROVIDER).order_by("id")
        return Response(ProviderSerializer(providers, many=True).data)
