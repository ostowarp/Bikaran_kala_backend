"""
تست‌های سرویس نقش‌ها (role_services.py) با دیتابیس.
"""
from django.test import TestCase

from apps.access.checks import has_store_permission
from apps.access.exceptions import (
    InvalidRoleError,
    PrivilegeEscalationError,
    RoleImmutableError,
    RoleInUseError,
    RoleNameTakenError,
)
from apps.access.factories import add_member, make_store, make_store_role, make_user
from apps.access.models import Role, StoreMembership
from apps.access.registry.catalog import expand_with_required
from apps.access.registry.types import STORE
from apps.access.roles.services import create_store_role, delete_store_role, update_store_role

MANAGER_CODES = {"members.role.manage", "products.product.view"}


def _preset(name):
    return Role.objects.get(scope=STORE, store__isnull=True, name=name)


class CreateRoleTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def test_create_by_owner(self):
        role = create_store_role(
            store=self.store,
            name="  صندوق‌دار ارشد  ",
            permission_codes=["pos.sale.void"],
            actor=self.owner,
        )
        self.assertEqual(role.name, "صندوق‌دار ارشد")
        self.assertFalse(role.is_system)
        self.assertEqual(role.store, self.store)
        self.assertEqual(
            set(role.permissions.values_list("code", flat=True)),
            {"pos.sale.void", "pos.session.view", "products.product.view"},
        )

    def test_create_without_actor(self):
        role = create_store_role(
            store=self.store, name="سیستمی", permission_codes=["products.product.view"]
        )
        self.assertEqual(role.permissions.count(), 1)

    def test_create_name_taken_by_preset(self):
        with self.assertRaises(RoleNameTakenError):
            create_store_role(
                store=self.store,
                name="مدیر فروشگاه",
                permission_codes=["products.product.view"],
                actor=self.owner,
            )

    def test_create_name_taken_in_same_store(self):
        create_store_role(
            store=self.store, name="تکراری", permission_codes=["products.product.view"]
        )
        with self.assertRaises(RoleNameTakenError):
            create_store_role(
                store=self.store,
                name="تکراری",
                permission_codes=["products.product.view"],
            )

    def test_same_name_allowed_in_other_store(self):
        _, other_store = make_store()
        create_store_role(
            store=self.store, name="مشترک", permission_codes=["products.product.view"]
        )
        role = create_store_role(
            store=other_store, name="مشترک", permission_codes=["products.product.view"]
        )
        self.assertEqual(role.store, other_store)

    def test_create_blocks_escalation(self):
        manager, _ = add_member(self.store, MANAGER_CODES)
        with self.assertRaises(PrivilegeEscalationError):
            create_store_role(
                store=self.store,
                name="خطرناک",
                permission_codes=["products.product.delete"],
                actor=manager,
            )
        self.assertFalse(Role.objects.filter(name="خطرناک").exists())

    def test_create_allows_what_actor_has(self):
        manager, _ = add_member(self.store, MANAGER_CODES)
        role = create_store_role(
            store=self.store,
            name="فقط مشاهده",
            permission_codes=["products.product.view"],
            actor=manager,
        )
        self.assertEqual(role.name, "فقط مشاهده")

    def test_create_invalid_codes(self):
        cases = {
            "empty": [],
            "unknown": ["bad.code.x"],
            "platform": ["platform.sellers.seller.view"],
            "mixed": ["products.product.view", "bad.code.x"],
        }
        for label, codes in cases.items():
            with self.subTest(label), self.assertRaises(InvalidRoleError):
                create_store_role(store=self.store, name="x", permission_codes=codes)

    def test_create_empty_name(self):
        with self.assertRaises(InvalidRoleError):
            create_store_role(
                store=self.store,
                name="   ",
                permission_codes=["products.product.view"],
            )


class UpdateRoleTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = create_store_role(
            store=self.store,
            name="نقش اصلی",
            permission_codes=["products.product.delete"],
            actor=self.owner,
        )

    def test_update_rename(self):
        role = update_store_role(role=self.role, name="نام جدید", actor=self.owner)
        role.refresh_from_db()
        self.assertEqual(role.name, "نام جدید")

    def test_update_same_name_is_ok(self):
        role = update_store_role(role=self.role, name="نقش اصلی", actor=self.owner)
        self.assertEqual(role.name, "نقش اصلی")

    def test_update_name_taken_by_preset(self):
        with self.assertRaises(RoleNameTakenError):
            update_store_role(role=self.role, name="حسابدار", actor=self.owner)

    def test_update_permissions(self):
        role = update_store_role(
            role=self.role, permission_codes=["pos.sale.void"], actor=self.owner
        )
        self.assertEqual(
            set(role.permissions.values_list("code", flat=True)),
            expand_with_required({"pos.sale.void"}),
        )

    def test_update_preset_is_immutable(self):
        with self.assertRaises(RoleImmutableError):
            update_store_role(
                role=_preset("صندوق‌دار"), name="نام دیگر", actor=self.owner
            )

    def test_update_only_checks_new_permissions(self):
        manager, _ = add_member(self.store, MANAGER_CODES)
        # چیز تازه‌ای اضافه نمی‌شود، پس مجاز است
        update_store_role(
            role=self.role,
            permission_codes=["products.product.delete", "products.product.view"],
            actor=manager,
        )
        # اضافه کردن «ویرایش محصول» که مدیر ندارد، ممنوع است
        with self.assertRaises(PrivilegeEscalationError):
            update_store_role(
                role=self.role,
                permission_codes=["products.product.delete", "products.product.update"],
                actor=manager,
            )
        self.assertFalse(
            self.role.permissions.filter(code="products.product.update").exists()
        )

    def test_update_invalid_codes(self):
        with self.assertRaises(InvalidRoleError):
            update_store_role(
                role=self.role, permission_codes=["bad.code.x"], actor=self.owner
            )


class DeleteRoleTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def test_delete_unused_role(self):
        role = make_store_role(self.store, {"products.product.view"})
        delete_store_role(role=role)
        self.assertFalse(Role.objects.filter(pk=role.pk).exists())

    def test_delete_role_in_use(self):
        role = make_store_role(self.store, {"products.product.view"})
        StoreMembership.objects.create(
            store=self.store, user=make_user(), role=role, is_active=True
        )
        with self.assertRaises(RoleInUseError):
            delete_store_role(role=role)
        self.assertTrue(Role.objects.filter(pk=role.pk).exists())

    def test_delete_preset_is_immutable(self):
        preset = _preset("صندوق‌دار")
        with self.assertRaises(RoleImmutableError):
            delete_store_role(role=preset)
        self.assertTrue(Role.objects.filter(pk=preset.pk).exists())

    def test_created_role_works_with_checks(self):
        role = create_store_role(
            store=self.store,
            name="امتحان",
            permission_codes=["pos.sale.create"],
            actor=self.owner,
        )
        user = make_user()
        StoreMembership.objects.create(
            store=self.store, user=user, role=role, is_active=True
        )
        self.assertTrue(has_store_permission(user, self.store, "pos.sale.create"))
        self.assertFalse(has_store_permission(user, self.store, "pos.sale.void"))