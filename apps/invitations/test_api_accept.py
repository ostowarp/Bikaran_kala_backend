"""
تست‌های API قبول دعوت‌نامه: پیش‌نمایش، قبول (کاربر موجود/تازه)، throttle.
"""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.factories import PASSWORD, make_store, make_store_role, make_user
from apps.access.models import StoreMembership
from django.contrib.auth import get_user_model

from .models import Invitation, InvitationStatus
from .serializers import mask_phone
from .services import cancel_invitation, create_invitation

User = get_user_model()
PHONE = "09125550002"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def error_code(response):
    return response.json()["error"]["code"]


class BaseInvitationApiTest(TestCase):
    def setUp(self):
        cache.clear()  # شمارندهٔ throttle از تست قبلی نماند
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})

    def tearDown(self):
        cache.clear()

    def _invite(self, phone=PHONE):
        return create_invitation(
            store=self.store,
            role=self.role,
            phone_number=phone,
            invited_by=self.owner,
        )


class PreviewApiTests(BaseInvitationApiTest):
    def setUp(self):
        super().setUp()
        self.url = reverse("invitation-preview")

    def _preview(self, token):
        return client_for().post(self.url, {"token": token}, format="json")

    def test_no_login_needed_and_shape(self):
        invitation, raw = self._invite()
        response = self._preview(raw)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["store_name"], self.store.name)
        self.assertEqual(data["role_name"], self.role.name)
        self.assertEqual(data["phone_masked"], mask_phone(PHONE))
        self.assertFalse(data["has_account"])
        self.assertIn("expires_at", data)

    def test_has_account_true_for_existing_user(self):
        employee = make_user()
        _, raw = self._invite(phone=employee.phone_number)
        self.assertTrue(self._preview(raw).json()["has_account"])

    def test_response_hides_full_phone_and_token(self):
        _, raw = self._invite()
        text = self._preview(raw).content.decode("utf-8")
        self.assertNotIn(PHONE, text)
        self.assertNotIn(raw, text)

    def test_preview_does_not_consume(self):
        invitation, raw = self._invite()
        self.assertEqual(self._preview(raw).status_code, 200)
        self.assertEqual(self._preview(raw).status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, InvitationStatus.PENDING)

    def test_unknown_token_is_404(self):
        response = self._preview("wrong-token")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "invitation_not_found")

    def test_cancelled_is_400(self):
        invitation, raw = self._invite()
        cancel_invitation(invitation=invitation)
        response = self._preview(raw)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_not_pending")

    def test_expired_is_400(self):
        invitation, raw = self._invite()
        Invitation.objects.filter(pk=invitation.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        response = self._preview(raw)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_expired")

    def test_missing_token_is_400(self):
        response = client_for().post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")

    def test_get_is_not_allowed(self):
        self.assertEqual(client_for().get(self.url).status_code, 405)


class AcceptApiTests(BaseInvitationApiTest):
    def setUp(self):
        super().setUp()
        self.url = reverse("invitation-accept")
        self.employee = make_user()
        self.invitation, self.raw = self._invite(phone=self.employee.phone_number)

    def test_unauthenticated_is_401(self):
        response = client_for().post(self.url, {"token": self.raw}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_accept_success(self):
        response = client_for(self.employee).post(
            self.url, {"token": self.raw}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["store_id"], self.store.pk)
        self.assertEqual(data["store_name"], self.store.name)
        self.assertEqual(data["role_id"], self.role.pk)
        membership = StoreMembership.objects.get(pk=data["membership_id"])
        self.assertEqual(membership.user, self.employee)
        self.assertTrue(membership.is_active)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.ACCEPTED)

    def test_phone_mismatch_is_403(self):
        intruder = make_user()
        response = client_for(intruder).post(
            self.url, {"token": self.raw}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(error_code(response), "invitation_phone_mismatch")
        self.assertEqual(StoreMembership.objects.count(), 0)

    def test_second_use_is_400(self):
        client = client_for(self.employee)
        client.post(self.url, {"token": self.raw}, format="json")
        response = client.post(self.url, {"token": self.raw}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_not_pending")

    def test_unknown_token_is_404(self):
        response = client_for(self.employee).post(
            self.url, {"token": "wrong-token"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "invitation_not_found")

    def test_missing_token_is_400(self):
        response = client_for(self.employee).post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")


class AcceptNewUserApiTests(BaseInvitationApiTest):
    def setUp(self):
        super().setUp()
        self.url = reverse("invitation-accept-new")
        self.invitation, self.raw = self._invite()

    def _post(self, **overrides):
        body = {
            "token": self.raw,
            "first_name": "علی",
            "last_name": "رضایی",
            "password": PASSWORD,
        }
        body.update(overrides)
        return client_for().post(self.url, body, format="json")

    def test_creates_user_membership_and_tokens(self):
        response = self._post()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        user = User.objects.get(phone_number=PHONE)
        self.assertEqual(user.first_name, "علی")
        self.assertEqual(data["store_id"], self.store.pk)
        self.assertIn("user", data)
        membership = StoreMembership.objects.get(pk=data["membership_id"])
        self.assertEqual(membership.user, user)
        self.assertTrue(membership.is_active)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.ACCEPTED)

    def test_auto_login_tokens_work(self):
        data = self._post().json()
        tokens = [
            v for v in data.values() if isinstance(v, str) and v.startswith("eyJ")
        ]
        self.assertEqual(len(tokens), 2)
        results = []
        for token in tokens:
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            results.append(client.get("/api/v1/auth/me/").status_code)
        # فقط access token روی me کار می‌کند؛ refresh token ۴۰۱ می‌گیرد
        self.assertEqual(sorted(results), [200, 401])

    def test_response_has_no_password(self):
        text = self._post().content.decode("utf-8")
        self.assertNotIn(PASSWORD, text)
        self.assertNotIn("password", text)

    def test_existing_account_is_400(self):
        make_existing = User.objects.create_user(
            phone_number=PHONE, password=PASSWORD
        )
        response = self._post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "account_already_exists")
        self.assertEqual(StoreMembership.objects.count(), 0)
        self.assertIsNotNone(make_existing.pk)

    def test_weak_password_is_400_and_no_user(self):
        response = self._post(password="123")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invalid_password")
        self.assertFalse(User.objects.filter(phone_number=PHONE).exists())

    def test_missing_fields_is_400(self):
        response = client_for().post(self.url, {"token": self.raw}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")
        self.assertFalse(User.objects.filter(phone_number=PHONE).exists())

    def test_second_use_is_400(self):
        self.assertEqual(self._post().status_code, 201)
        response = self._post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_not_pending")

    def test_garbage_auth_header_does_not_block(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer garbage.token.value")
        response = client.post(
            self.url,
            {
                "token": self.raw,
                "first_name": "علی",
                "last_name": "رضایی",
                "password": PASSWORD,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)


class ThrottleApiTests(BaseInvitationApiTest):
    def test_preview_is_throttled_after_20_requests(self):
        url = reverse("invitation-preview")
        client = client_for()
        for _ in range(20):
            response = client.post(url, {"token": "x"}, format="json")
            self.assertEqual(response.status_code, 404)
        response = client.post(url, {"token": "x"}, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(error_code(response), "throttled")

    def test_accept_new_is_throttled_after_20_requests(self):
        url = reverse("invitation-accept-new")
        client = client_for()
        body = {
            "token": "x",
            "first_name": "علی",
            "last_name": "رضایی",
            "password": PASSWORD,
        }
        for _ in range(20):
            response = client.post(url, body, format="json")
            self.assertEqual(response.status_code, 404)
        response = client.post(url, body, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(error_code(response), "throttled")