"""
تست‌های تغییر نقش عضو فروشگاه (API و سرویس).
"""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.checks import has_store_permission
from apps.access.exceptions import (
    CannotChangeOwnMembershipError,
    InvalidRoleError,
    MemberNotActiveError,
    MemberNotFoundError,
)
from apps.access.factories import (
    add_member,
    add_platform_member,
    make_store,
    make_store_role,
    make_user,
)
from apps.access.members.services import change_store_member_role
from apps.access.models import Role, StoreMembership
from apps.access.registry.types import STORE


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class ChangeMemberRoleApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.target, self.membership = add_member(
            self.store, {"pos.sale.create"}
        )
        self.old_role_id = self.membership.role_id
        self.new_role = make_store_role(self.store, {"members.member.view"})

    def url(self, user_id):
        return reverse("store-member-detail", args=[self.store.pk, user_id])

    def patch(self, actor, user_id, body):
        return client_for(actor).patch(self.url(user_id), body, format="json")

    def current_role_id(self, membership):
        membership.refresh_from_db()
        return membership.role_id

    def test_owner_can_change_role(self):
        response = self.patch(
            self.owner, self.target.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["user_id"], self.target.pk)
        self.assertEqual(data["role_id"], self.new_role.pk)
        self.assertEqual(data["role_name"], self.new_role.name)
        self.assertTrue(data["is_active"])
        self.assertEqual(
            self.current_role_id(self.membership), self.new_role.pk
        )

    def test_changed_role_changes_permissions(self):
        self.assertTrue(
            has_store_permission(self.target, self.store, "pos.sale.create")
        )
        self.patch(self.owner, self.target.pk, {"role_id": self.new_role.pk})
        self.assertTrue(
            has_store_permission(self.target, self.store, "members.member.view")
        )
        self.assertFalse(
            has_store_permission(self.target, self.store, "pos.sale.create")
        )

    def test_manager_with_role_manage_can_change(self):
        manager, _ = add_member(self.store, {"members.role.manage"})
        response = self.patch(
            manager, self.target.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.current_role_id(self.membership), self.new_role.pk
        )

    def test_manager_can_assign_role_stronger_than_own(self):
        manager, _ = add_member(self.store, {"members.role.manage"})
        stronger = make_store_role(self.store, {"pos.sale.void"})
        response = self.patch(
            manager, self.target.pk, {"role_id": stronger.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.current_role_id(self.membership), stronger.pk)

    def test_member_without_permission_is_403(self):
        viewer, _ = add_member(self.store, {"customers.customer.view"})
        response = self.patch(
            viewer, self.target.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_outsider_is_404(self):
        response = self.patch(
            make_user(), self.target.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_unauthenticated_is_401(self):
        response = client_for().patch(
            self.url(self.target.pk),
            {"role_id": self.new_role.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_cannot_change_own_role(self):
        manager, membership = add_member(self.store, {"members.role.manage"})
        old_role_id = membership.role_id
        response = self.patch(
            manager, manager.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["code"], "cannot_change_own_membership"
        )
        self.assertEqual(self.current_role_id(membership), old_role_id)

    def test_unknown_user_is_404(self):
        response = self.patch(
            self.owner, 999999, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "not_found")

    def test_user_of_other_store_is_404(self):
        _, other_store = make_store()
        other_user, other_membership = add_member(
            other_store, {"pos.sale.create"}
        )
        old_role_id = other_membership.role_id
        response = self.patch(
            self.owner, other_user.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.current_role_id(other_membership), old_role_id)

    def test_inactive_member_is_400(self):
        StoreMembership.objects.filter(pk=self.membership.pk).update(
            is_active=False
        )
        response = self.patch(
            self.owner, self.target.pk, {"role_id": self.new_role.pk}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["code"], "member_not_active"
        )
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_role_of_other_store_is_400(self):
        _, other_store = make_store()
        foreign = make_store_role(other_store, {"members.member.view"})
        response = self.patch(
            self.owner, self.target.pk, {"role_id": foreign.pk}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "invalid_role")
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_unknown_role_is_400(self):
        response = self.patch(self.owner, self.target.pk, {"role_id": 999999})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "invalid_role")

    def test_platform_role_is_400(self):
        _, platform_membership = add_platform_member(set())
        response = self.patch(
            self.owner,
            self.target.pk,
            {"role_id": platform_membership.role_id},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "invalid_role")
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_preset_role_can_be_assigned(self):
        preset = Role.objects.get(
            scope=STORE, store__isnull=True, name="صندوق‌دار"
        )
        response = self.patch(
            self.owner, self.target.pk, {"role_id": preset.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.current_role_id(self.membership), preset.pk)

    def test_missing_role_id_is_400(self):
        response = self.patch(self.owner, self.target.pk, {})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_unknown_field_is_400(self):
        response = self.patch(
            self.owner,
            self.target.pk,
            {"role_id": self.new_role.pk, "is_active": False},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.current_role_id(self.membership), self.old_role_id
        )

    def test_same_role_changes_nothing(self):
        old = timezone.now() - timedelta(days=1)
        StoreMembership.objects.filter(pk=self.membership.pk).update(
            updated_at=old
        )
        self.membership.refresh_from_db()
        before = self.membership.updated_at
        response = self.patch(
            self.owner, self.target.pk, {"role_id": self.old_role_id}
        )
        self.assertEqual(response.status_code, 200)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.updated_at, before)
        self.assertEqual(self.membership.role_id, self.old_role_id)

    def test_updated_at_is_refreshed(self):
        old = timezone.now() - timedelta(days=1)
        StoreMembership.objects.filter(pk=self.membership.pk).update(
            updated_at=old
        )
        self.patch(self.owner, self.target.pk, {"role_id": self.new_role.pk})
        self.membership.refresh_from_db()
        self.assertGreater(self.membership.updated_at, old)

    def test_put_is_not_allowed(self):
        response = client_for(self.owner).put(
            self.url(self.target.pk),
            {"role_id": self.new_role.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 405)


class ChangeMemberRoleServiceTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.user, self.membership = add_member(
            self.store, {"pos.sale.create"}
        )
        self.old_role_id = self.membership.role_id
        self.new_role = make_store_role(self.store, {"members.member.view"})

    def test_actor_cannot_change_own_role(self):
        manager, membership = add_member(self.store, {"members.role.manage"})
        old_role_id = membership.role_id
        with self.assertRaises(CannotChangeOwnMembershipError):
            change_store_member_role(
                store=self.store,
                user=manager,
                role=self.new_role,
                actor=manager,
            )
        membership.refresh_from_db()
        self.assertEqual(membership.role_id, old_role_id)

    def test_inactive_member_is_rejected(self):
        StoreMembership.objects.filter(pk=self.membership.pk).update(
            is_active=False
        )
        with self.assertRaises(MemberNotActiveError):
            change_store_member_role(
                store=self.store, user=self.user, role=self.new_role
            )

    def test_non_member_is_not_found(self):
        with self.assertRaises(MemberNotFoundError):
            change_store_member_role(
                store=self.store, user=make_user(), role=self.new_role
            )

    def test_role_of_other_store_is_rejected(self):
        _, other_store = make_store()
        foreign = make_store_role(other_store, {"members.member.view"})
        with self.assertRaises(InvalidRoleError):
            change_store_member_role(
                store=self.store, user=self.user, role=foreign
            )
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.role_id, self.old_role_id)