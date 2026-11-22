"""
تست‌های سرویس اعضا (member_services.py) با دیتابیس.
"""
from itertools import count

from django.test import TestCase

from apps.access.checks import has_platform_permission, has_store_access, has_store_permission
from apps.access.exceptions import (
    InvalidRoleError,
    MemberAlreadyExistsError,
    MemberNotFoundError,
    OwnerCannotBeMemberError,
    PrivilegeEscalationError,
)
from apps.access.factories import add_member, add_platform_member, make_store, make_store_role, make_user
from apps.access.members.services import (
    add_store_member,
    deactivate_platform_member,
    deactivate_store_member,
    set_platform_role,
)
from apps.access.models import Permission, PlatformMembership, Role, StoreMembership
from apps.access.registry.catalog import expand_with_required
from apps.access.registry.types import PLATFORM, STORE

_names = count(1)


def _platform_role(codes):
    role = Role.objects.create(
        scope=PLATFORM,
        store=None,
        name=f"نقش پلتفرم تست {next(_names)}",
        is_system=False,
    )
    role.permissions.set(
        Permission.objects.filter(code__in=expand_with_required(codes))
    )
    return role


class AddStoreMemberTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"pos.sale.create"})

    def test_add_new_member(self):
        user = make_user()
        membership = add_store_member(
            store=self.store, user=user, role=self.role, invited_by=self.owner
        )
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.invited_by, self.owner)
        self.assertTrue(has_store_access(user, self.store))
        self.assertTrue(has_store_permission(user, self.store, "pos.sale.create"))
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.void"))

    def test_add_with_preset_role(self):
        preset = Role.objects.get(scope=STORE, store__isnull=True, name="صندوق‌دار")
        user = make_user()
        membership = add_store_member(
            store=self.store, user=user, role=preset, invited_by=self.owner
        )
        self.assertEqual(membership.role, preset)

    def test_owner_cannot_be_member(self):
        with self.assertRaises(OwnerCannotBeMemberError):
            add_store_member(store=self.store, user=self.owner, role=self.role)
        self.assertFalse(StoreMembership.objects.filter(user=self.owner).exists())

    def test_role_of_other_store_is_rejected(self):
        _, other_store = make_store()
        foreign_role = make_store_role(other_store, {"pos.sale.create"})
        user = make_user()
        with self.assertRaises(InvalidRoleError):
            add_store_member(store=self.store, user=user, role=foreign_role)
        self.assertFalse(StoreMembership.objects.filter(user=user).exists())

    def test_platform_role_is_rejected(self):
        user = make_user()
        with self.assertRaises(InvalidRoleError):
            add_store_member(
                store=self.store,
                user=user,
                role=_platform_role({"platform.sellers.seller.view"}),
            )

    def test_duplicate_active_member_is_rejected(self):
        user = make_user()
        add_store_member(store=self.store, user=user, role=self.role)
        with self.assertRaises(MemberAlreadyExistsError):
            add_store_member(store=self.store, user=user, role=self.role)
        self.assertEqual(StoreMembership.objects.filter(user=user).count(), 1)

    def test_inactive_member_is_reactivated(self):
        user, membership = add_member(self.store, {"pos.sale.create"})
        deactivate_store_member(store=self.store, user=user, actor=self.owner)
        new_role = make_store_role(self.store, {"products.product.view"})

        again = add_store_member(
            store=self.store, user=user, role=new_role, invited_by=self.owner
        )

        self.assertEqual(again.pk, membership.pk)
        self.assertTrue(again.is_active)
        self.assertEqual(again.role, new_role)
        self.assertEqual(StoreMembership.objects.filter(user=user).count(), 1)
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.create"))
        self.assertTrue(has_store_permission(user, self.store, "products.product.view"))

    def test_add_blocks_escalation(self):
        manager, _ = add_member(
            self.store, {"members.member.invite", "products.product.view"}
        )
        strong_role = make_store_role(self.store, {"products.product.delete"})
        user = make_user()
        with self.assertRaises(PrivilegeEscalationError):
            add_store_member(
                store=self.store, user=user, role=strong_role, invited_by=manager
            )
        self.assertFalse(StoreMembership.objects.filter(user=user).exists())

    def test_add_allows_role_within_inviter_permissions(self):
        manager, _ = add_member(
            self.store, {"members.member.invite", "products.product.view"}
        )
        weak_role = make_store_role(self.store, {"products.product.view"})
        user = make_user()
        membership = add_store_member(
            store=self.store, user=user, role=weak_role, invited_by=manager
        )
        self.assertTrue(membership.is_active)

    def test_add_without_inviter(self):
        strong_role = make_store_role(self.store, {"accounting.journal.reverse"})
        membership = add_store_member(
            store=self.store, user=make_user(), role=strong_role
        )
        self.assertIsNone(membership.invited_by)

    def test_superuser_inviter_is_exempt(self):
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        strong_role = make_store_role(self.store, {"accounting.journal.reverse"})
        membership = add_store_member(
            store=self.store, user=make_user(), role=strong_role, invited_by=admin
        )
        self.assertTrue(membership.is_active)


class DeactivateStoreMemberTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def test_deactivate_by_owner(self):
        user, _ = add_member(self.store, {"pos.sale.create"})
        deactivate_store_member(store=self.store, user=user, actor=self.owner)
        self.assertFalse(has_store_access(user, self.store))
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.create"))

    def test_deactivate_keeps_the_record(self):
        user, membership = add_member(self.store, {"pos.sale.create"})
        deactivate_store_member(store=self.store, user=user, actor=self.owner)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)

    def test_deactivate_already_inactive_is_ok(self):
        user, _ = add_member(self.store, {"pos.sale.create"})
        deactivate_store_member(store=self.store, user=user, actor=self.owner)
        result = deactivate_store_member(store=self.store, user=user, actor=self.owner)
        self.assertFalse(result.is_active)

    def test_deactivate_non_member(self):
        with self.assertRaises(MemberNotFoundError):
            deactivate_store_member(
                store=self.store, user=make_user(), actor=self.owner
            )

    def test_deactivate_member_of_other_store(self):
        _, other_store = make_store()
        user, _ = add_member(other_store, {"pos.sale.create"})
        with self.assertRaises(MemberNotFoundError):
            deactivate_store_member(store=self.store, user=user, actor=self.owner)

    def test_cannot_deactivate_stronger_member(self):
        manager, _ = add_member(self.store, {"members.member.deactivate"})
        strong, strong_membership = add_member(self.store, {"products.product.delete"})
        with self.assertRaises(PrivilegeEscalationError):
            deactivate_store_member(store=self.store, user=strong, actor=manager)
        strong_membership.refresh_from_db()
        self.assertTrue(strong_membership.is_active)

    def test_can_deactivate_weaker_member(self):
        manager, _ = add_member(
            self.store, {"members.member.deactivate", "products.product.view"}
        )
        weak, weak_membership = add_member(self.store, {"products.product.view"})
        deactivate_store_member(store=self.store, user=weak, actor=manager)
        weak_membership.refresh_from_db()
        self.assertFalse(weak_membership.is_active)

    def test_deactivate_without_actor(self):
        user, membership = add_member(self.store, {"products.product.delete"})
        deactivate_store_member(store=self.store, user=user)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)


class PlatformMemberTests(TestCase):
    def test_set_role_for_new_user(self):
        user = make_user()
        role = _platform_role({"platform.sellers.seller.approve"})
        membership = set_platform_role(user=user, role=role)
        self.assertTrue(membership.is_active)
        self.assertTrue(has_platform_permission(user, "platform.sellers.seller.approve"))
        self.assertTrue(has_platform_permission(user, "platform.sellers.seller.view"))

    def test_set_role_changes_existing_role(self):
        user, _ = add_platform_member({"platform.sellers.seller.view"})
        new_role = _platform_role({"platform.support.ticket.reply"})
        membership = set_platform_role(user=user, role=new_role)
        self.assertEqual(membership.role, new_role)
        self.assertEqual(PlatformMembership.objects.filter(user=user).count(), 1)
        self.assertFalse(has_platform_permission(user, "platform.sellers.seller.view"))
        self.assertTrue(has_platform_permission(user, "platform.support.ticket.reply"))

    def test_store_role_is_rejected(self):
        _, store = make_store()
        store_role = make_store_role(store, {"pos.sale.create"})
        user = make_user()
        with self.assertRaises(InvalidRoleError):
            set_platform_role(user=user, role=store_role)
        self.assertFalse(PlatformMembership.objects.filter(user=user).exists())

    def test_set_role_blocks_escalation(self):
        actor, _ = add_platform_member({"platform.users.user.view"})
        strong_role = _platform_role({"platform.sellers.seller.approve"})
        target = make_user()
        with self.assertRaises(PrivilegeEscalationError):
            set_platform_role(user=target, role=strong_role, actor=actor)
        self.assertFalse(PlatformMembership.objects.filter(user=target).exists())

    def test_cannot_change_role_of_stronger_member(self):
        actor, _ = add_platform_member({"platform.sellers.seller.view"})
        target, target_membership = add_platform_member(
            {"platform.sellers.seller.approve"}
        )
        original_role = target_membership.role
        weak_role = _platform_role({"platform.sellers.seller.view"})
        with self.assertRaises(PrivilegeEscalationError):
            set_platform_role(user=target, role=weak_role, actor=actor)
        target_membership.refresh_from_db()
        self.assertEqual(target_membership.role, original_role)

    def test_superuser_can_set_any_role(self):
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        role = _platform_role({"platform.settings.setting.update"})
        membership = set_platform_role(user=make_user(), role=role, actor=admin)
        self.assertTrue(membership.is_active)

    def test_set_role_reactivates_inactive_member(self):
        user, _ = add_platform_member({"platform.sellers.seller.view"})
        deactivate_platform_member(user=user)
        role = _platform_role({"platform.support.ticket.view"})
        membership = set_platform_role(user=user, role=role)
        self.assertTrue(membership.is_active)
        self.assertTrue(has_platform_permission(user, "platform.support.ticket.view"))

    def test_deactivate_platform_member(self):
        user, membership = add_platform_member({"platform.sellers.seller.view"})
        deactivate_platform_member(user=user)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)
        self.assertFalse(has_platform_permission(user, "platform.sellers.seller.view"))

    def test_deactivate_unknown_member(self):
        with self.assertRaises(MemberNotFoundError):
            deactivate_platform_member(user=make_user())

    def test_deactivate_blocks_stronger_member(self):
        actor, _ = add_platform_member({"platform.sellers.seller.view"})
        target, target_membership = add_platform_member(
            {"platform.sellers.seller.approve"}
        )
        with self.assertRaises(PrivilegeEscalationError):
            deactivate_platform_member(user=target, actor=actor)
        target_membership.refresh_from_db()
        self.assertTrue(target_membership.is_active)

    def test_deactivate_already_inactive_is_ok(self):
        user, _ = add_platform_member({"platform.sellers.seller.view"})
        deactivate_platform_member(user=user)
        result = deactivate_platform_member(user=user)
        self.assertFalse(result.is_active)