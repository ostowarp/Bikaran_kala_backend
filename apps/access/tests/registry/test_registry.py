"""
تست‌های دفتر کل مجوزها، وابستگی‌ها و نقش‌های آماده.
این تست‌ها به دیتابیس دست نمی‌زنند.
"""
from django.test import SimpleTestCase

from apps.access.registry.catalog import (
    ALL_MODULES,
    ALL_PERMISSIONS,
    EXTRA_REQUIRES,
    PERMISSIONS_BY_CODE,
    PLATFORM_CODES,
    SENSITIVE_CODES,
    STORE_CODES,
    expand_with_required,
)
from apps.access.registry.presets import PLATFORM_PRESETS, PRESET_ROLES, STORE_PRESETS
from apps.access.registry.types import PLATFORM, STORE, S, build_module


def _preset(presets, name):
    for role in presets:
        if role.name == name:
            return role
    raise AssertionError(f"preset not found: {name}")


class CatalogTests(SimpleTestCase):
    def test_total_counts(self):
        self.assertEqual(len(ALL_PERMISSIONS), 204)
        self.assertEqual(len(STORE_CODES), 129)
        self.assertEqual(len(PLATFORM_CODES), 75)

    def test_module_counts(self):
        self.assertEqual(len([m for m in ALL_MODULES if m.scope == STORE]), 16)
        self.assertEqual(len([m for m in ALL_MODULES if m.scope == PLATFORM]), 13)

    def test_codes_are_unique(self):
        codes = [p.code for p in ALL_PERMISSIONS]
        self.assertEqual(len(codes), len(set(codes)))

    def test_platform_codes_have_platform_prefix(self):
        for code in PLATFORM_CODES:
            self.assertTrue(code.startswith("platform."), code)
        for code in STORE_CODES:
            self.assertFalse(code.startswith("platform."), code)

    def test_every_module_has_a_view_permission(self):
        for module in ALL_MODULES:
            self.assertTrue(
                any(p.code.endswith(".view") for p in module.permissions),
                module.code,
            )

    def test_sensitive_marks(self):
        self.assertIn("pos.sale.void", SENSITIVE_CODES)
        self.assertIn("accounting.journal.reverse", SENSITIVE_CODES)
        self.assertNotIn("products.product.view", SENSITIVE_CODES)
        # سند حسابداری حذف نمی‌شود، فقط برگشت می‌خورد
        self.assertNotIn("accounting.journal.delete", PERMISSIONS_BY_CODE)

    def test_extra_requires_point_to_known_codes(self):
        self.assertTrue(EXTRA_REQUIRES)
        for code, required in EXTRA_REQUIRES.items():
            self.assertIn(code, PERMISSIONS_BY_CODE)
            for req in required:
                self.assertIn(req, PERMISSIONS_BY_CODE)


class DependencyTests(SimpleTestCase):
    def test_action_pulls_in_view(self):
        self.assertEqual(
            expand_with_required({"products.product.update"}),
            {"products.product.update", "products.product.view"},
        )

    def test_chain_for_pos_void(self):
        self.assertEqual(
            expand_with_required({"pos.sale.void"}),
            {"pos.sale.void", "pos.session.view", "products.product.view"},
        )

    def test_view_only_is_unchanged(self):
        self.assertEqual(
            expand_with_required({"products.product.view"}),
            {"products.product.view"},
        )

    def test_unknown_code_is_ignored(self):
        self.assertEqual(expand_with_required({"bad.code.x"}), {"bad.code.x"})

    def test_platform_dependency(self):
        self.assertEqual(
            expand_with_required({"platform.sellers.store_data.view"}),
            {
                "platform.sellers.store_data.view",
                "platform.sellers.seller.view",
                "platform.sellers.store.view",
            },
        )


class BuildModuleTests(SimpleTestCase):
    def test_duplicate_code_is_rejected(self):
        with self.assertRaises(ValueError):
            build_module(STORE, "demo", "x", [("item.view", "a"), ("item.view", "b")])

    def test_invalid_code_is_rejected(self):
        with self.assertRaises(ValueError):
            build_module(STORE, "demo", "x", [("Item.View", "a")])

    def test_unknown_scope_is_rejected(self):
        with self.assertRaises(ValueError):
            build_module("nope", "demo", "x", [("item.view", "a", S)])


class PresetTests(SimpleTestCase):
    def test_preset_counts(self):
        self.assertEqual(len(PRESET_ROLES), 16)
        self.assertEqual(len(STORE_PRESETS), 9)
        self.assertEqual(len(PLATFORM_PRESETS), 7)

    def test_presets_stay_in_their_scope(self):
        for role in STORE_PRESETS:
            self.assertTrue(role.codes <= STORE_CODES, role.name)
        for role in PLATFORM_PRESETS:
            self.assertTrue(role.codes <= PLATFORM_CODES, role.name)

    def test_presets_include_their_dependencies(self):
        for role in PRESET_ROLES:
            self.assertEqual(expand_with_required(role.codes), set(role.codes), role.name)

    def test_observer_has_no_sensitive_permission(self):
        observer = _preset(STORE_PRESETS, "ناظر فروشگاه")
        self.assertFalse(observer.codes & SENSITIVE_CODES)

    def test_cashier_cannot_void_or_discount(self):
        cashier = _preset(STORE_PRESETS, "صندوق‌دار")
        self.assertIn("pos.sale.create", cashier.codes)
        self.assertNotIn("pos.sale.void", cashier.codes)
        self.assertNotIn("pos.sale.discount.apply", cashier.codes)

    def test_store_manager_exclusions_hold(self):
        manager = _preset(STORE_PRESETS, "مدیر فروشگاه")
        for code in (
            "members.role.manage",
            "store.settings.update",
            "settlements.payout.request",
            "accounting.period.close",
        ):
            self.assertNotIn(code, manager.codes)
        # هیچ مجوزی از بخش گزارش فعالیت‌ها نباید داشته باشد
        self.assertFalse([c for c in manager.codes if c.startswith("audit.")])
    
    def test_pricing_permissions_in_presets(self):
        manager = _preset(STORE_PRESETS, "مدیر فروشگاه")
        self.assertNotIn("pricing.settings.update", manager.codes)
        self.assertIn("pricing.tax_rate.manage", manager.codes)

        accountant = _preset(STORE_PRESETS, "حسابدار")
        self.assertIn("pricing.tax_class.manage", accountant.codes)
        self.assertIn("pricing.tax_rate.manage", accountant.codes)
        self.assertIn("pricing.settings.view", accountant.codes)
        self.assertNotIn("pricing.settings.update", accountant.codes)

        product_manager = _preset(STORE_PRESETS, "مسئول محصولات")
        self.assertIn("pricing.tax_class.view", product_manager.codes)
        self.assertNotIn("pricing.tax_class.manage", product_manager.codes)

        observer = _preset(STORE_PRESETS, "ناظر فروشگاه")
        self.assertIn("pricing.tax_rate.view", observer.codes)
        self.assertFalse(observer.codes & SENSITIVE_CODES)

        platform_admin = _preset(PLATFORM_PRESETS, "مدیر پلتفرم")
        self.assertIn("platform.pricing.currency.manage", platform_admin.codes)

    def test_platform_admin_has_everything(self):
        admin = _preset(PLATFORM_PRESETS, "مدیر پلتفرم")
        self.assertEqual(set(admin.codes), set(PLATFORM_CODES))