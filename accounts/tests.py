from rest_framework.test import APITestCase

from wallet.models import Wallet

from .models import User


class AccountTests(APITestCase):
    def test_register_user_creates_wallet_and_token(self):
        response = self.client.post(
            "/api/accounts/register/",
            {"username": "ravi", "password": "pass1234", "role": "USER"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn("token", response.data)
        self.assertTrue(Wallet.objects.filter(user__username="ravi").exists())

    def test_provider_needs_per_minute_rate(self):
        response = self.client.post(
            "/api/accounts/register/",
            {"username": "doc", "password": "pass1234", "role": "PROVIDER"},
        )
        self.assertEqual(response.status_code, 400)

    def test_login_returns_token(self):
        User.objects.create_user(username="ravi", password="pass1234")
        response = self.client.post("/api/accounts/login/", {"username": "ravi", "password": "pass1234"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
