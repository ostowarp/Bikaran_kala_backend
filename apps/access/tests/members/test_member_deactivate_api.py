"""
تست‌های غیرفعال‌کردن عضو فروشگاه (API و نگهبان «خودت را نه»).
"""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.checks import has_store_access
from apps.access.exceptions import CannotChangeOwnMembershipError
from apps.access.factories import add_member, make_store, make_user
from apps.access.members.services import deactivate_store_member
from apps.access.models import StoreMembership


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class DeactivateMemberApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.target, self.target_membership = add_member(
            self.store, {"pos.sale.create"}
        )

    def url(self, user_id):
        return reverse(
            "store-member-deactivate", args=[self.store.pk, user_id]
        )

    def post(self, actor, user_id):
        return client_for(actor).post(self.url(user_id), format="json")

    def is_active(self, membership):
        membership.refresh_from_db()
        return membership.is_active

    def test_owner_can_deactivate(self):
        response = self.post(self.owner, self.target.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["user_id"], self.target.pk)
        self.assertEqual(data["role_id"], self.target_membership.role_id)
        self.assertFalse(data["is_active"])
        self.assertFalse(self.is_active(self.target_membership))

    def test_deactivated_member_loses_access(self):
        self.assertTrue(has_store_access(self.target, self.store))
        self.post(self.owner, self.target.pk)
        self.assertFalse(has_store_access(self.target, self.store))

    def test_manager_with_equal_or_higher_role_can_deactivate(self):
        manager, _ = add_member(
            self.store, {"members.member.deactivate", "pos.sale.create"}
        )
        response = self.post(manager, self.target.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.is_active(self.target_membership))

    def test_manager_cannot_deactivate_stronger_member(self):
        manager, _ = add_member(self.store, {"members.member.deactivate"})
        response = self.post(manager, self.target.pk)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["error"]["code"], "privilege_escalation"
        )
        self.assertTrue(self.is_active(self.target_membership))

    def test_member_without_permission_is_403(self):
        viewer, _ = add_member(self.store, {"customers.customer.view"})
        response = self.post(viewer, self.target.pk)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.is_active(self.target_membership))

    def test_outsider_is_404(self):
        response = self.post(make_user(), self.target.pk)
        self.assertEqual(response.status_code, 404)
        self.assertTrue(self.is_active(self.target_membership))

    def test_unauthenticated_is_401(self):
        response = client_for().post(self.url(self.target.pk), format="json")
        self.assertEqual(response.status_code, 401)
        self.assertTrue(self.is_active(self.target_membership))

    def test_cannot_deactivate_self(self):
        manager, membership = add_member(
            self.store, {"members.member.deactivate"}
        )
        response = self.post(manager, manager.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["code"], "cannot_change_own_membership"
        )
        self.assertTrue(self.is_active(membership))

    def test_unknown_user_is_404(self):
        response = self.post(self.owner, 999999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "not_found")

    def test_user_of_other_store_is_404(self):
        _, other_store = make_store()
        other_user, other_membership = add_member(
            other_store, {"pos.sale.create"}
        )
        response = self.post(self.owner, other_user.pk)
        self.assertEqual(response.status_code, 404)
        self.assertTrue(self.is_active(other_membership))

    def test_already_inactive_member_stays_inactive(self):
        StoreMembership.objects.filter(pk=self.target_membership.pk).update(
            is_active=False
        )
        response = self.post(self.owner, self.target.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["is_active"])

    def test_get_is_not_allowed(self):
        response = client_for(self.owner).get(self.url(self.target.pk))
        self.assertEqual(response.status_code, 405)


class DeactivateOwnMembershipServiceTests(TestCase):
    def test_actor_cannot_deactivate_self(self):
        _, store = make_store()
        user, membership = add_member(store, {"members.member.deactivate"})
        with self.assertRaises(CannotChangeOwnMembershipError):
            deactivate_store_member(store=store, user=user, actor=user)
        membership.refresh_from_db()
        self.assertTrue(membership.is_active)