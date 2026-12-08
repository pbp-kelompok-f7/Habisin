from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase


class MobileLogoutTests(APITestCase):
    def test_logging_out_revokes_only_the_signed_in_accounts_token(self):
        users = get_user_model().objects
        first = users.create_user("planner", email="planner@example.org", password="test-password")
        second = users.create_user("neighbor")
        other_token = Token.objects.create(user=second)
        login = self.client.post(
            "/api/auth/login/", {"email": first.email, "password": "test-password"}, format="json"
        )
        self.assertEqual(login.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")
        self.assertEqual(self.client.get("/api/meals-planner/week/").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 200)
        self.assertEqual(self.client.get("/api/meals-planner/week/").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {other_token.key}")
        self.assertEqual(self.client.get("/api/meals-planner/week/").status_code, 200)
