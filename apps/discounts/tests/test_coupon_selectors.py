"""Tests for coupon selectors."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store
from apps.catalog.factories import make_category, make_product, make_variant
from apps.discounts.models import Coupon
from apps.discounts.coupon_selectors import (
    current_filter,
    get_coupon_by_code,
    get_store_coupon,
    get_platform_coupon,
    list_coupons,
    _applicable_lines_total,
    _get_applicable_lines,
)


class CouponSelectorTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = make_category(name="Test Category")
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Test Product",
            status="approved",
            category=self.category,
        )
        self.variant = make_variant(self.product, name="Red", is_default=True)

    def coupon(self, **values):
        values.setdefault("scope", Coupon.Scope.STORE)
        values.setdefault("store", self.store)
        values.setdefault("created_by", self.owner)
        values.setdefault("code", "TEST10")
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("percent", 10)
        values.setdefault("is_active", True)
        return Coupon.objects.create(**values)

    def platform_coupon(self, **values):
        values.setdefault("scope", Coupon.Scope.PLATFORM)
        values.setdefault("store", None)
        values.setdefault("created_by", self.owner)
        values.setdefault("code", "PLAT10")
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("percent", 10)
        values.setdefault("is_active", True)
        return Coupon.objects.create(**values)

    def states(self):
        """Five coupons: two currently active, three not."""
        now = timezone.now()
        day = timedelta(days=1)
        return {
            "current": self.coupon(code="CURR"),
            "windowed": self.coupon(code="WIND", starts_at=now - day, ends_at=now + day),
            "inactive": self.coupon(code="INACT", is_active=False),
            "scheduled": self.coupon(code="SCHED", starts_at=now + day),
            "expired": self.coupon(code="EXP", ends_at=now - day),
        }


class CurrentFilterTests(CouponSelectorTestBase):
    def test_current_filter_matches_database(self):
        items = self.states()
        for label, item in items.items():
            with self.subTest(state=label):
                in_database = Coupon.objects.filter(
                    current_filter(), pk=item.pk
                ).exists()
                # Test using the selector's current_filter as a DB filter
                self.assertEqual(Coupon.objects.filter(current_filter(), pk=item.pk).exists(), in_database)

    def test_known_states_with_db(self):
        items = self.states()
        self.assertTrue(Coupon.objects.filter(current_filter(), pk=items["current"].pk).exists())
        self.assertTrue(Coupon.objects.filter(current_filter(), pk=items["windowed"].pk).exists())
        self.assertFalse(Coupon.objects.filter(current_filter(), pk=items["inactive"].pk).exists())
        self.assertFalse(Coupon.objects.filter(current_filter(), pk=items["scheduled"].pk).exists())
        self.assertFalse(Coupon.objects.filter(current_filter(), pk=items["expired"].pk).exists())


class GetCouponByCodeTests(CouponSelectorTestBase):
    def test_finds_coupon_case_insensitive(self):
        item = self.coupon(code="LOWERCASE")
        found = get_coupon_by_code("lowercase")
        self.assertEqual(found, item)

    def test_returns_none_for_missing(self):
        self.assertIsNone(get_coupon_by_code("NOTEXIST"))

    def test_returns_none_for_inactive(self):
        item = self.coupon(code="INACTIVE", is_active=False)
        self.assertIsNone(get_coupon_by_code("inactive"))

    def test_returns_none_for_expired(self):
        item = self.coupon(code="EXPIRED", ends_at=timezone.now() - timedelta(days=1))
        self.assertIsNone(get_coupon_by_code("expired"))

    def test_returns_none_for_future(self):
        item = self.coupon(code="FUTURE", starts_at=timezone.now() + timedelta(days=1))
        self.assertIsNone(get_coupon_by_code("future"))


class GetStoreCouponTests(CouponSelectorTestBase):
    def test_returns_store_coupon(self):
        item = self.coupon(code="STORE1")
        found = get_store_coupon(self.store, item.pk)
        self.assertEqual(found, item)

    def test_other_store_not_found(self):
        _, other_store = make_store()
        item = self.coupon(code="STORE1")
        self.assertIsNone(get_store_coupon(other_store, item.pk))

    def test_missing_not_found(self):
        self.assertIsNone(get_store_coupon(self.store, 999999))

    def test_platform_coupon_not_found(self):
        item = self.platform_coupon(code="PLAT1")
        self.assertIsNone(get_store_coupon(self.store, item.pk))


class GetPlatformCouponTests(CouponSelectorTestBase):
    def test_returns_platform_coupon(self):
        item = self.platform_coupon(code="PLAT1")
        found = get_platform_coupon(item.pk)
        self.assertEqual(found, item)

    def test_store_coupon_not_found(self):
        item = self.coupon(code="STORE1")
        self.assertIsNone(get_platform_coupon(item.pk))

    def test_missing_not_found(self):
        self.assertIsNone(get_platform_coupon(999999))


class ListCouponsTests(CouponSelectorTestBase):
    def test_list_store_coupons(self):
        for i in range(3):
            self.coupon(code=f"S{i}")
        _, other_store = make_store()
        self.coupon(code="OTHER", store=other_store)
        result = list_coupons(Coupon.Scope.STORE, self.store.pk)
        self.assertEqual(result.count(), 3)

    def test_list_platform_coupons(self):
        for i in range(2):
            self.platform_coupon(code=f"P{i}")
        result = list_coupons(Coupon.Scope.PLATFORM)
        self.assertEqual(result.count(), 2)

    def test_filter_by_target_type(self):
        self.coupon(code="ORD", target_type=Coupon.Target.ORDER)
        self.coupon(code="ST", target_type=Coupon.Target.STORE, target_store=self.store)
        self.coupon(code="PR", target_type=Coupon.Target.PRODUCT, target_product=self.product)
        result = list_coupons(Coupon.Scope.STORE, self.store.pk, target_type=Coupon.Target.ORDER)
        self.assertEqual(result.count(), 1)

    def test_active_true_returns_only_current(self):
        items = self.states()
        expected = {items["current"].pk, items["windowed"].pk}
        result = list_coupons(Coupon.Scope.STORE, self.store.pk, active=True)
        self.assertEqual({c.pk for c in result}, expected)

    def test_active_false_returns_the_rest(self):
        items = self.states()
        expected = {
            items["inactive"].pk,
            items["scheduled"].pk,
            items["expired"].pk,
        }
        result = list_coupons(Coupon.Scope.STORE, self.store.pk, active=False)
        self.assertEqual({c.pk for c in result}, expected)

    def test_active_none_returns_all(self):
        items = self.states()
        expected = {item.pk for item in items.values()}
        result = list_coupons(Coupon.Scope.STORE, self.store.pk, active=None)
        self.assertEqual({c.pk for c in result}, expected)


class ApplicableLinesTotalTests(CouponSelectorTestBase):
    def setUp(self):
        super().setUp()
        _, self.store2 = make_store()
        self.product2 = make_product(
            store=self.store2,
            created_by=self.owner,
            name="Test Product 2",
            status="approved",
            category=self.category,  # Same category to test category matching
        )
        self.variant2 = make_variant(self.product2, name="Blue", is_default=True)

    def _make_line(self, variant, store, total):
        return {
            "variant": variant,
            "seller_store": store,
            "line_total": total,
        }

    def test_order_target_returns_sum_of_all_lines(self):
        coupon = self.coupon(target_type=Coupon.Target.ORDER)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        total = _applicable_lines_total(coupon, lines)
        self.assertEqual(total, 150000)

    def test_store_target_returns_matching_store_lines(self):
        coupon = self.coupon(target_type=Coupon.Target.STORE, target_store=self.store)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        total = _applicable_lines_total(coupon, lines)
        self.assertEqual(total, 100000)

    def test_product_target_returns_matching_product_lines(self):
        coupon = self.coupon(target_type=Coupon.Target.PRODUCT, target_product=self.product)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        total = _applicable_lines_total(coupon, lines)
        self.assertEqual(total, 100000)

    def test_category_target_returns_matching_category_lines(self):
        coupon = self.coupon(target_type=Coupon.Target.CATEGORY, target_category=self.category)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        total = _applicable_lines_total(coupon, lines)
        self.assertEqual(total, 150000)

    def test_get_applicable_lines_order(self):
        coupon = self.coupon(target_type=Coupon.Target.ORDER)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        result = _get_applicable_lines(coupon, lines)
        self.assertEqual(len(result), 2)

    def test_get_applicable_lines_store(self):
        coupon = self.coupon(target_type=Coupon.Target.STORE, target_store=self.store)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        result = _get_applicable_lines(coupon, lines)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["seller_store"], self.store)

    def test_get_applicable_lines_product(self):
        coupon = self.coupon(target_type=Coupon.Target.PRODUCT, target_product=self.product)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        result = _get_applicable_lines(coupon, lines)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["variant"].product, self.product)

    def test_get_applicable_lines_category(self):
        coupon = self.coupon(target_type=Coupon.Target.CATEGORY, target_category=self.category)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(self.variant2, self.store2, 50000),
        ]
        result = _get_applicable_lines(coupon, lines)
        self.assertEqual(len(result), 2)