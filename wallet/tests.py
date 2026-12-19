from decimal import Decimal

from rest_framework.test import APIClient, APITestCase

from accounts.models import User

from .models import RechargeTransaction, Wallet


class WalletTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass1234", role=User.ROLE_USER)
        self.wallet = Wallet.objects.create(user=self.user)
        self.user_client = APIClient()
        self.user_client.force_authenticate(user=self.user)

    def initiate_recharge(self, amount):
        response = self.user_client.post("/api/wallet/recharge/", {"amount": amount})
        self.assertEqual(response.status_code, 201)
        return response.data["reference"]

    def send_callback(self, reference, status):
        # Webhook is called without any login, like a real gateway
        return APIClient().post("/api/wallet/recharge/callback/", {"reference": reference, "status": status})

    def test_view_balance(self):
        response = self.user_client.get("/api/wallet/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["balance"]), Decimal("0.00"))

    def test_successful_recharge_credits_wallet(self):
        reference = self.initiate_recharge("500.00")
        response = self.send_callback(reference, "success")

        self.assertEqual(response.status_code, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("500.00"))

    def test_failed_recharge_does_not_credit_wallet(self):
        reference = self.initiate_recharge("500.00")
        self.send_callback(reference, "failed")

        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("0.00"))
        self.assertEqual(RechargeTransaction.objects.get(reference=reference).status, "failed")

    # Required test 5
    def test_duplicate_success_callback_credits_wallet_only_once(self):
        reference = self.initiate_recharge("500.00")

        first = self.send_callback(reference, "success")
        second = self.send_callback(reference, "success")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("500.00"))

    def test_callback_with_unknown_reference_returns_404(self):
        response = self.send_callback("11111111-1111-1111-1111-111111111111", "success")
        self.assertEqual(response.status_code, 404)
