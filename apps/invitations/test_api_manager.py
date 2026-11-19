"""
تست‌های API دعوت‌نامه سمت مدیر: ساخت، فهرست، لغو، تمدید + ضد IDOR.
"""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.factories import (
    add_member,
    make_store,
    make_store_role,
    make_user,
)

from .models import Invitation, InvitationStatus
from .services import create_invitation, hash_token

PHONE = "09125550001"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def error_code(response):
    return response.json()["error"]["code"]


class ManagerCreateListApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})
        self.url = reverse("store-invitations", kwargs={"store_id": self.store.pk})

    def _post(self, user, **overrides):
        body = {"phone_number": PHONE, "role_id": self.role.pk}
        body.update(overrides)
        return client_for(user).post(self.url, body, format="json")

    def test_unauthenticated_is_401(self):
        self.assertEqual(client_for().get(self.url).status_code, 401)
        self.assertEqual(client_for().post(self.url, {}, format="json").status_code, 401)

    def test_owner_creates_and_gets_token_once(self):
        response = self._post(self.owner)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["phone_number"], PHONE)
        self.assertEqual(data["role_id"], self.role.pk)
        self.assertEqual(data["role_name"], self.role.name)
        self.assertFalse(data["is_expired"])
        self.assertNotIn("token_hash", data)
        invitation = Invitation.objects.get(pk=data["id"])
        self.assertEqual(invitation.token_hash, hash_token(data["token"]))
        self.assertEqual(invitation.invited_by, self.owner)

    def test_list_never_contains_token(self):
        self._post(self.owner)
        response = client_for(self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        items = response.json()
        self.assertEqual(len(items), 1)
        self.assertNotIn("token", items[0])
        self.assertNotIn("token_hash", items[0])

    def test_list_shows_expired_flag(self):
        invitation, _ = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )
        Invitation.objects.filter(pk=invitation.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        items = client_for(self.owner).get(self.url).json()
        self.assertTrue(items[0]["is_expired"])
        self.assertEqual(items[0]["status"], "pending")

    def test_list_only_this_store(self):
        other_owner, other_store = make_store()
        other_role = make_store_role(other_store, {"store.profile.view"})
        create_invitation(
            store=other_store, role=other_role, phone_number=PHONE,
            invited_by=other_owner,
        )
        items = client_for(self.owner).get(self.url).json()
        self.assertEqual(items, [])

    def test_outsider_gets_404(self):
        stranger = make_user()
        self.assertEqual(client_for(stranger).get(self.url).status_code, 404)
        response = self._post(stranger)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        self.assertEqual(client_for(member).get(self.url).status_code, 403)
        response = self._post(member)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(error_code(response), "permission_denied")
        self.assertEqual(Invitation.objects.count(), 0)

    def test_member_with_permission_can_create(self):
        manager, _ = add_member(
            self.store, {"members.member.invite", "store.profile.view"}
        )
        response = self._post(manager)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["invited_by"], manager.pk)

    def test_escalation_is_403(self):
        manager, _ = add_member(self.store, {"members.member.invite"})
        strong = make_store_role(self.store, {"store.profile.update"})
        response = self._post(manager, role_id=strong.pk)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(error_code(response), "privilege_escalation")
        self.assertEqual(Invitation.objects.count(), 0)

    def test_role_from_other_store_is_400(self):
        _, other_store = make_store()
        other_role = make_store_role(other_store, {"store.profile.view"})
        response = self._post(self.owner, role_id=other_role.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invalid_role")

    def test_unknown_role_is_400(self):
        response = self._post(self.owner, role_id=999999)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invalid_role")

    def test_invalid_phone_is_400(self):
        response = self._post(self.owner, phone_number="123")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invalid_phone")

    def test_missing_fields_is_400(self):
        response = client_for(self.owner).post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")

    def test_inviting_owner_is_400(self):
        response = self._post(self.owner, phone_number=self.owner.phone_number)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "owner_cannot_be_member")


class ManagerCancelRenewApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})
        self.invitation, self.raw = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )

    def _url(self, name, store=None, invitation=None):
        return reverse(
            name,
            kwargs={
                "store_id": (store or self.store).pk,
                "invitation_id": (invitation or self.invitation).pk,
            },
        )

    def _other_store_invitation(self):
        other_owner, other_store = make_store()
        other_role = make_store_role(other_store, {"store.profile.view"})
        invitation, _ = create_invitation(
            store=other_store, role=other_role, phone_number=PHONE,
            invited_by=other_owner,
        )
        return other_owner, other_store, invitation

    def test_unauthenticated_is_401(self):
        for name in ("store-invitation-cancel", "store-invitation-renew"):
            with self.subTest(name=name):
                response = client_for().post(self._url(name))
                self.assertEqual(response.status_code, 401)

    def test_owner_cancels(self):
        response = client_for(self.owner).post(self._url("store-invitation-cancel"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.CANCELLED)

    def test_cancel_twice_is_400(self):
        client = client_for(self.owner)
        client.post(self._url("store-invitation-cancel"))
        response = client.post(self._url("store-invitation-cancel"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_not_pending")

    def test_outsider_gets_404(self):
        stranger = make_user()
        for name in ("store-invitation-cancel", "store-invitation-renew"):
            with self.subTest(name=name):
                response = client_for(stranger).post(self._url(name))
                self.assertEqual(response.status_code, 404)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.PENDING)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        for name in ("store-invitation-cancel", "store-invitation-renew"):
            with self.subTest(name=name):
                response = client_for(member).post(self._url(name))
                self.assertEqual(response.status_code, 403)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.PENDING)

    def test_cancel_other_store_invitation_is_404(self):
        # IDOR: مدیر فروشگاه A با آدرس فروشگاه خودش، دعوت فروشگاه B را هدف می‌گیرد
        _, _, foreign = self._other_store_invitation()
        url = self._url("store-invitation-cancel", invitation=foreign)
        response = client_for(self.owner).post(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "invitation_not_found")
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, InvitationStatus.PENDING)

    def test_unknown_invitation_is_404(self):
        url = reverse(
            "store-invitation-cancel",
            kwargs={"store_id": self.store.pk, "invitation_id": 999999},
        )
        response = client_for(self.owner).post(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "invitation_not_found")

    def test_owner_renews_gets_new_token(self):
        response = client_for(self.owner).post(self._url("store-invitation-renew"))
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertNotEqual(data["id"], self.invitation.pk)
        self.assertEqual(data["status"], "pending")
        self.assertNotEqual(data["token"], self.raw)
        self.assertEqual(
            Invitation.objects.get(pk=data["id"]).token_hash,
            hash_token(data["token"]),
        )
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.CANCELLED)

    def test_renew_other_store_invitation_is_404(self):
        _, _, foreign = self._other_store_invitation()
        url = self._url("store-invitation-renew", invitation=foreign)
        response = client_for(self.owner).post(url)
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, InvitationStatus.PENDING)

    def test_renew_cancelled_is_400(self):
        client = client_for(self.owner)
        client.post(self._url("store-invitation-cancel"))
        response = client.post(self._url("store-invitation-renew"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "invitation_not_pending")

    def test_renew_expired_pending_works(self):
        Invitation.objects.filter(pk=self.invitation.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        response = client_for(self.owner).post(self._url("store-invitation-renew"))
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["is_expired"])