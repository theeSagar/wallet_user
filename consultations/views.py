from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsProviderRole, IsUserRole

from . import services
from .models import ConsultationSession
from .serializers import AssignSessionSerializer, ConsultationSessionSerializer


def get_my_session(user, session_id):
    """A user sees only their own sessions; a provider sees only sessions assigned to them."""
    if user.role == User.ROLE_PROVIDER:
        return get_object_or_404(ConsultationSession, id=session_id, provider=user)
    return get_object_or_404(ConsultationSession, id=session_id, user=user)


def ended_by_for(user):
    if user.role == User.ROLE_PROVIDER:
        return ConsultationSession.ENDED_BY_PROVIDER
    return ConsultationSession.ENDED_BY_USER


class SessionListCreateView(APIView):
    def get(self, request):
        if request.user.role == User.ROLE_PROVIDER:
            sessions = ConsultationSession.objects.filter(provider=request.user)
        else:
            sessions = ConsultationSession.objects.filter(user=request.user)
        return Response(ConsultationSessionSerializer(sessions.order_by("-id"), many=True).data)

    def post(self, request):
        if request.user.role != User.ROLE_USER:
            return Response({"detail": "Only USER accounts can create sessions."}, status=status.HTTP_403_FORBIDDEN)

        session = services.create_session(request.user)
        return Response(ConsultationSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class SessionDetailView(APIView):
    def get(self, request, session_id):
        session = get_my_session(request.user, session_id)
        return Response(ConsultationSessionSerializer(session).data)


class AssignSessionView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        serializer = AssignSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = get_object_or_404(User, id=serializer.validated_data["provider_id"], role=User.ROLE_PROVIDER)

        session = services.assign_session(session.id, provider)
        return Response(ConsultationSessionSerializer(session).data)


class AcceptSessionView(APIView):
    permission_classes = [IsProviderRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.accept_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)


class StartSessionView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.start_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)


class EndSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.end_session(session.id, ended_by_for(request.user))
        return Response(ConsultationSessionSerializer(session).data)


class CancelSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.cancel_session(session.id, ended_by_for(request.user))
        return Response(ConsultationSessionSerializer(session).data)


class BillSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.bill_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)
