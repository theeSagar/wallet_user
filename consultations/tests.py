from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import User
from wallet.models import Wallet

from .models import ConsultationSession


class SessionTestBase(APITestCase):
    """Shared helpers. Provider rate is 50 per minute, so the minimum to start is 250."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass1234", role=User.ROLE_USER)
        self.wallet = Wallet.objects.create(user=self.user)
        self.provider = User.objects.create_user(
            username="provider1", password="pass1234",
            role=User.ROLE_PROVIDER, per_minute_rate=Decimal("50.00"),
        )
        self.user_client = self.client_for(self.user)
        self.provider_client = self.client_for(self.provider)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def recharge(self, amount):
        """Recharge through the real API: initiate, then success callback."""
        response = self.user_client.post("/api/wallet/recharge/", {"amount": amount})
        APIClient().post(
            "/api/wallet/recharge/callback/",
            {"reference": response.data["reference"], "status": "success"},
        )

    def create_accepted_session(self):
        response = self.user_client.post("/api/sessions/")
        session_id = response.data["id"]
        self.user_client.post(f"/api/sessions/{session_id}/assign/", {"provider_id": self.provider.id})
        self.provider_client.post(f"/api/sessions/{session_id}/accept/")
        return session_id

    def start_session(self, session_id):
        return self.user_client.post(f"/api/sessions/{session_id}/start/")

    def pretend_session_started_ago(self, session_id, minutes, seconds=0):
        """Move started_at into the past so we do not have to wait in tests."""
        ConsultationSession.objects.filter(id=session_id).update(
            started_at=timezone.now() - timedelta(minutes=minutes, seconds=seconds)
        )

    def bill(self, session_id):
        return self.user_client.post(f"/api/sessions/{session_id}/bill/")

    def wallet_balance(self):
        self.wallet.refresh_from_db()
        return self.wallet.balance


class RequiredScenarioTests(SessionTestBase):
    # Required test 1
    def test_cannot_start_session_with_less_than_5_minutes_balance(self):
        self.recharge("200.00")  # needs 5 x 50 = 250
        session_id = self.create_accepted_session()

        response = self.start_session(session_id)

        self.assertEqual(response.status_code, 400)
        self.assertIn("Insufficient balance", response.data["detail"])
        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_ACCEPTED)
        self.assertEqual(self.wallet_balance(), Decimal("200.00"))

    # Required test 2
    def test_happy_path(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        response = self.start_session(session_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], ConsultationSession.STATUS_IN_PROGRESS)

        self.pretend_session_started_ago(session_id, minutes=2, seconds=10)
        response = self.bill(session_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["billed_minutes"], 2)

        response = self.user_client.post(f"/api/sessions/{session_id}/end/")
        self.assertEqual(response.status_code, 200)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_USER)
        self.assertEqual(session.billed_minutes, 2)
        self.assertEqual(session.total_billed, Decimal("100.00"))
        self.assertEqual(self.wallet_balance(), Decimal("400.00"))

    # Required test 3 (same numbers as the assignment example: 40 left, 50 per minute)
    def test_session_auto_ends_when_balance_runs_out(self):
        self.recharge("290.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        self.pretend_session_started_ago(session_id, minutes=5, seconds=5)
        response = self.bill(session_id)  # 5 minutes x 50 = 250 charged, 40 left

        self.assertEqual(response.status_code, 200)
        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_SYSTEM)
        self.assertEqual(session.end_reason, ConsultationSession.REASON_INSUFFICIENT_BALANCE)
        self.assertEqual(session.billed_minutes, 5)
        self.assertGreaterEqual(session.talk_time_seconds, 305)
        self.assertEqual(self.wallet_balance(), Decimal("40.00"))

    def test_late_billing_never_makes_wallet_negative(self):
        self.recharge("300.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        # Billing was not called for 10 minutes, but money covers only 6
        self.pretend_session_started_ago(session_id, minutes=10)
        self.bill(session_id)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_SYSTEM)
        self.assertEqual(session.billed_minutes, 6)
        self.assertEqual(self.wallet_balance(), Decimal("0.00"))

    # Required test 4
    def test_ending_session_before_start_returns_400(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()

        response = self.user_client.post(f"/api/sessions/{session_id}/end/")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Cannot end a session", response.data["detail"])

    def test_starting_unassigned_session_returns_400(self):
        self.recharge("500.00")
        session_id = self.user_client.post("/api/sessions/").data["id"]

        response = self.start_session(session_id)

        self.assertEqual(response.status_code, 400)

    # Required test 6
    def test_duplicate_billing_does_not_charge_twice(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)
        self.pretend_session_started_ago(session_id, minutes=1, seconds=5)

        self.bill(session_id)
        self.bill(session_id)
        self.bill(session_id)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.billed_minutes, 1)
        self.assertEqual(self.wallet_balance(), Decimal("450.00"))


class ExtraRuleTests(SessionTestBase):
    def test_user_cannot_have_two_sessions_in_progress(self):
        self.recharge("1000.00")
        first_id = self.create_accepted_session()
        second_id = self.create_accepted_session()
        self.start_session(first_id)

        response = self.start_session(second_id)

        self.assertEqual(response.status_code, 400)
        self.assertIn("already have a session", response.data["detail"])

    def test_provider_can_end_session(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        response = self.provider_client.post(f"/api/sessions/{session_id}/end/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ended_by"], ConsultationSession.ENDED_BY_PROVIDER)

    def test_per_minute_cost_is_fixed_after_start(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        # Provider raises the price while the session is running
        self.provider.per_minute_rate = Decimal("100.00")
        self.provider.save()

        self.pretend_session_started_ago(session_id, minutes=1, seconds=5)
        self.bill(session_id)

        self.assertEqual(self.wallet_balance(), Decimal("450.00"))

    def test_only_provider_can_accept(self):
        session_id = self.user_client.post("/api/sessions/").data["id"]
        self.user_client.post(f"/api/sessions/{session_id}/assign/", {"provider_id": self.provider.id})

        response = self.user_client.post(f"/api/sessions/{session_id}/accept/")

        self.assertEqual(response.status_code, 403)

    def test_cancel_before_start(self):
        session_id = self.create_accepted_session()

        response = self.user_client.post(f"/api/sessions/{session_id}/cancel/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], ConsultationSession.STATUS_CANCELLED)

    def test_billing_a_completed_session_returns_400(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)
        self.user_client.post(f"/api/sessions/{session_id}/end/")

        response = self.bill(session_id)

        self.assertEqual(response.status_code, 400)
