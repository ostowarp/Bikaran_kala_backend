"""
تست‌های نگهبان دسترسی (checks.py) با دیتابیس.
"""
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from apps.access.checks import (
    get_user_platform_permission_codes,
    get_user_store_permission_codes,
    has_platform_permission,
    has_store_access,
    has_store_permission,
)
from apps.access.exceptions import UnknownPermissionError
from apps.access.factories import add_member, add_platform_member, make_store, make_user
from apps.access.registry.catalog import PLATFORM_CODES, STORE_CODES, expand_with_required

CASHIER_CODES = {"pos.session.view", "pos.sale.create"}


class StoreCheckTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def test_owner_has_every_store_permission(self):
        self.assertTrue(has_store_access(self.owner, self.store))
        self.assertTrue(has_store_permission(self.owner, self.store, "pos.sale.void"))
        self.assertEqual(
            get_user_store_permission_codes(self.owner, self.store), set(STORE_CODES)
        )

    def test_owner_of_other_store_has_nothing_here(self):
        other_owner, _ = make_store()
        self.assertFalse(has_store_access(other_owner, self.store))
        self.assertFalse(has_store_permission(other_owner, self.store, "pos.sale.void"))

    def test_outsider_has_no_access(self):
        outsider = make_user()
        self.assertFalse(has_store_access(outsider, self.store))
        self.assertEqual(get_user_store_permission_codes(outsider, self.store), set())

    def test_member_has_only_role_permissions(self):
        user, _ = add_member(self.store, CASHIER_CODES)
        self.assertTrue(has_store_access(user, self.store))
        self.assertTrue(has_store_permission(user, self.store, "pos.sale.create"))
        # وابستگی خودکار
        self.assertTrue(has_store_permission(user, self.store, "products.product.view"))
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.void"))
        self.assertFalse(has_store_permission(user, self.store, "accounting.journal.view"))

    def test_member_codes_match_role(self):
        user, _ = add_member(self.store, CASHIER_CODES)
        self.assertEqual(
            get_user_store_permission_codes(user, self.store),
            expand_with_required(CASHIER_CODES),
        )

    def test_membership_in_other_store_gives_nothing(self):
        user, _ = add_member(self.store, CASHIER_CODES)
        _, other_store = make_store()
        self.assertFalse(has_store_access(user, other_store))
        self.assertFalse(has_store_permission(user, other_store, "pos.sale.create"))

    def test_inactive_membership_is_denied(self):
        user, membership = add_member(self.store, CASHIER_CODES)
        membership.is_active = False
        membership.save()
        self.assertFalse(has_store_access(user, self.store))
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.create"))
        self.assertEqual(get_user_store_permission_codes(user, self.store), set())

    def test_inactive_owner_is_denied(self):
        self.owner.is_active = False
        self.owner.save()
        self.assertFalse(has_store_access(self.owner, self.store))
        self.assertFalse(has_store_permission(self.owner, self.store, "pos.sale.create"))

    def test_superuser_has_everything(self):
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        self.assertTrue(has_store_access(admin, self.store))
        self.assertTrue(has_store_permission(admin, self.store, "pos.sale.void"))

    def test_anonymous_is_denied(self):
        anonymous = AnonymousUser()
        self.assertFalse(has_store_access(anonymous, self.store))
        self.assertFalse(has_store_permission(anonymous, self.store, "pos.sale.create"))

    def test_unknown_code_raises(self):
        with self.assertRaises(UnknownPermissionError):
            has_store_permission(self.owner, self.store, "bad.code.x")

    def test_platform_code_is_unknown_in_store_check(self):
        with self.assertRaises(UnknownPermissionError):
            has_store_permission(
                self.owner, self.store, "platform.sellers.seller.view"
            )


class PlatformCheckTests(TestCase):
    def test_normal_user_has_nothing(self):
        user = make_user()
        self.assertFalse(has_platform_permission(user, "platform.sellers.seller.view"))
        self.assertEqual(get_user_platform_permission_codes(user), set())

    def test_platform_member_has_role_permissions(self):
        user, _ = add_platform_member({"platform.sellers.seller.approve"})
        self.assertTrue(has_platform_permission(user, "platform.sellers.seller.approve"))
        # وابستگی خودکار
        self.assertTrue(has_platform_permission(user, "platform.sellers.seller.view"))
        self.assertFalse(has_platform_permission(user, "platform.sellers.seller.suspend"))

    def test_inactive_platform_membership_is_denied(self):
        user, membership = add_platform_member({"platform.sellers.seller.view"})
        membership.is_active = False
        membership.save()
        self.assertFalse(has_platform_permission(user, "platform.sellers.seller.view"))

    def test_superuser_has_all_platform_permissions(self):
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        self.assertEqual(
            get_user_platform_permission_codes(admin), set(PLATFORM_CODES)
        )

    def test_store_owner_gets_no_platform_permission(self):
        owner, _ = make_store()
        self.assertFalse(has_platform_permission(owner, "platform.sellers.seller.view"))

    def test_unknown_code_raises(self):
        user = make_user()
        with self.assertRaises(UnknownPermissionError):
            has_platform_permission(user, "pos.sale.void")