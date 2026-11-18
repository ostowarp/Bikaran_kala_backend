from django.core.cache import cache
from rest_framework.test import APITestCase

from .models import User

STRONG_PASSWORD = "Zx9!kLm2-test"
REGISTER_URL = "/api/v1/auth/register/"
LOGIN_URL = "/api/v1/auth/login/"
REFRESH_URL = "/api/v1/auth/refresh/"
LOGOUT_URL = "/api/v1/auth/logout/"
ME_URL = "/api/v1/auth/me/"


class AuthAPITestCase(APITestCase):
    def setUp(self) -> None:
        # شمارنده محدودیت نرخ در cache است؛ بین تست‌ها پاک می‌شود
        cache.clear()


class RegisterTests(AuthAPITestCase):
    def test_register_with_phone(self) -> None:
        response = self.client.post(
            REGISTER_URL,
            {"phone_number": "۰۹۱۲۱۲۳۴۵۶۷", "password": STRONG_PASSWORD, "first_name": "علی"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["user"]["phone_number"], "09121234567")
        self.assertNotIn("password", body["user"])
        self.assertIn("access", body)
        self.assertIn("refresh", body)

        user = User.objects.get(phone_number="09121234567")
        self.assertTrue(user.check_password(STRONG_PASSWORD))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_register_with_email_only(self) -> None:
        response = self.client.post(
            REGISTER_URL,
            {"email": "Ali@Example.com", "password": STRONG_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user"]["email"], "ali@example.com")
        self.assertIsNone(response.json()["user"]["phone_number"])

    def test_register_requires_phone_or_email(self) -> None:
        response = self.client.post(
            REGISTER_URL, {"password": STRONG_PASSWORD}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "validation_error")
        self.assertIn("non_field_errors", error["details"])

    def test_register_duplicate_phone(self) -> None:
        User.objects.create_user("09121234567", password=STRONG_PASSWORD)

        response = self.client.post(
            REGISTER_URL,
            {"phone_number": "+989121234567", "password": STRONG_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("phone_number", response.json()["error"]["details"])

    def test_register_duplicate_email_ignores_case(self) -> None:
        User.objects.create_user(email="ali@example.com", password=STRONG_PASSWORD)

        response = self.client.post(
            REGISTER_URL,
            {"email": "ALI@Example.com", "password": STRONG_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json()["error"]["details"])

    def test_register_weak_password(self) -> None:
        response = self.client.post(
            REGISTER_URL,
            {"phone_number": "09121234567", "password": "12345678"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.json()["error"]["details"])
        self.assertFalse(User.objects.filter(phone_number="09121234567").exists())

    def test_register_invalid_phone(self) -> None:
        response = self.client.post(
            REGISTER_URL,
            {"phone_number": "12345", "password": STRONG_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("phone_number", response.json()["error"]["details"])


class LoginTests(AuthAPITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = User.objects.create_user(
            "09121234567", email="ali@example.com", password=STRONG_PASSWORD
        )

    def _login(self, identifier: str, password: str = STRONG_PASSWORD):
        return self.client.post(
            LOGIN_URL, {"identifier": identifier, "password": password}, format="json"
        )

    def test_login_with_phone(self) -> None:
        response = self._login("۰۹۱۲۱۲۳۴۵۶۷")

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.json())
        self.assertEqual(response.json()["user"]["id"], self.user.id)

    def test_login_with_email(self) -> None:
        response = self._login("ALI@example.com")

        self.assertEqual(response.status_code, 200)
        self.assertIn("refresh", response.json())

    def test_wrong_password_and_unknown_user_give_same_error(self) -> None:
        wrong_password = self._login("09121234567", "wrong-password")
        unknown_user = self._login("09129999999")

        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.json(), unknown_user.json())

    def test_inactive_user_cannot_login(self) -> None:
        self.user.is_active = False
        self.user.save()

        self.assertEqual(self._login("09121234567").status_code, 401)

    def test_login_is_throttled(self) -> None:
        for _ in range(10):
            self.assertEqual(self._login("09121234567", "bad").status_code, 401)

        response = self._login("09121234567", "bad")

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "throttled")


class TokenAndProfileTests(AuthAPITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = User.objects.create_user("09121234567", password=STRONG_PASSWORD)

    def _login_tokens(self) -> dict:
        response = self.client.post(
            LOGIN_URL,
            {"identifier": "09121234567", "password": STRONG_PASSWORD},
            format="json",
        )
        return response.json()

    def _authenticate(self, access: str) -> None:
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def test_me_requires_authentication(self) -> None:
        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "not_authenticated")

    def test_me_rejects_garbage_token(self) -> None:
        self.client.credentials(HTTP_AUTHORIZATION="Bearer garbage")

        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "token_not_valid")

    def test_me_returns_profile(self) -> None:
        self._authenticate(self._login_tokens()["access"])

        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phone_number"], "09121234567")

    def test_patch_me_updates_names_only(self) -> None:
        self._authenticate(self._login_tokens()["access"])

        response = self.client.patch(
            ME_URL,
            {
                "first_name": "علی",
                "last_name": "رضایی",
                "phone_number": "09129999999",
                "email": "hacker@example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "علی")
        self.assertEqual(self.user.last_name, "رضایی")
        self.assertEqual(self.user.phone_number, "09121234567")
        self.assertIsNone(self.user.email)

    def test_refresh_rotates_and_blacklists_old_token(self) -> None:
        old_refresh = self._login_tokens()["refresh"]

        first = self.client.post(REFRESH_URL, {"refresh": old_refresh}, format="json")
        self.assertEqual(first.status_code, 200)
        self.assertIn("access", first.json())
        self.assertNotEqual(first.json()["refresh"], old_refresh)

        reuse = self.client.post(REFRESH_URL, {"refresh": old_refresh}, format="json")
        self.assertEqual(reuse.status_code, 401)
        self.assertEqual(reuse.json()["error"]["code"], "token_not_valid")

    def test_logout_blacklists_refresh_token(self) -> None:
        refresh = self._login_tokens()["refresh"]

        logout = self.client.post(LOGOUT_URL, {"refresh": refresh}, format="json")
        self.assertEqual(logout.status_code, 204)

        response = self.client.post(REFRESH_URL, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 401)