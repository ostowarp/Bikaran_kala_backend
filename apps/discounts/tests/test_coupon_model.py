"""Tests for the Coupon model."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct
from apps.discounts.models import Coupon


class CouponModelTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Test Product",
            status=CatalogProduct.Status.APPROVED,
        )
        self.variant = make_variant(self.product, name="Red", is_default=True)

    def coupon_data(self, **values):
        """Coupon fields with sensible defaults (not saved)."""
        values.setdefault("scope", Coupon.Scope.STORE)
        values.setdefault("store", self.store)
        values.setdefault("created_by", self.owner)
        values.setdefault("code", "TEST10")
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        if values["discount_type"] == Coupon.DiscountType.PERCENT:
            values.setdefault("percent", 10)
        else:
            values.setdefault("fixed_amount", 50000)
        values.setdefault("is_active", True)
        return values

    def coupon(self, **values):
        """Create a coupon with default values."""
        return Coupon.objects.create(**self.coupon_data(**values))

    def unsaved_coupon(self, **values):
        """An unsaved coupon with default values."""
        return Coupon(**self.coupon_data(**values))

    def test_create_coupon_with_defaults(self):
        item = self.coupon()
        item.refresh_from_db()
        self.assertEqual(item.scope, Coupon.Scope.STORE)
        self.assertEqual(item.store, self.store)
        self.assertEqual(item.code, "TEST10")
        self.assertTrue(item.is_active)
        self.assertEqual(item.used_count, 0)

    def test_create_coupon_percent_type(self):
        item = self.coupon(discount_type=Coupon.DiscountType.PERCENT)
        item.refresh_from_db()
        self.assertEqual(item.discount_type, Coupon.DiscountType.PERCENT)
        self.assertEqual(item.percent, 10)
        self.assertIsNone(item.fixed_amount)

    def test_create_coupon_fixed_type(self):
        item = self.coupon(discount_type=Coupon.DiscountType.FIXED, fixed_amount=50000)
        item.refresh_from_db()
        self.assertEqual(item.discount_type, Coupon.DiscountType.FIXED)
        self.assertEqual(item.fixed_amount, 50000)
        self.assertIsNone(item.percent)

    def test_code_uppercase_normalization(self):
        Coupon.objects.create(
            code="lowercase10",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        coupon = Coupon.objects.get(code="LOWERCASE10")
        self.assertEqual(coupon.code, "LOWERCASE10")

    def test_code_must_be_unique(self):
        self.coupon()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Coupon.objects.create(
                code="TEST10",
                scope=Coupon.Scope.STORE,
                store=self.store,
                created_by=self.owner,
                target_type=Coupon.Target.ORDER,
                discount_type=Coupon.DiscountType.PERCENT,
                percent=10,
                is_active=True,
            )

    def test_scope_matches_store(self):
        """Store scope must have a store; platform scope must not."""
        # Store scope with store = ok
        item = self.coupon()
        self.assertIsNotNone(item.store)

        # Platform scope with store = null
        coupon = Coupon(
            code="PLAT10",
            scope=Coupon.Scope.PLATFORM,
            store=None,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        coupon.full_clean()
        coupon.save()
        self.assertIsNone(coupon.store)

    def test_target_matches_discount_type(self):
        """Percent + fixed_amount constraint."""
        # Percent discount: fixed_amount must be null
        item = self.coupon(discount_type=Coupon.DiscountType.PERCENT)
        item.full_clean()
        item.save()

        # Fixed discount with percent set is rejected by the DB constraint
        item2 = self.unsaved_coupon(
            discount_type=Coupon.DiscountType.FIXED,
            percent=10,
            fixed_amount=50000,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            item2.save()

    def test_percent_range_1_to_99(self):
        """Percent must be between 1 and 99."""
        for bad in (0, 100):
            with self.subTest(percent=bad):
                coupon = self.unsaved_coupon(percent=bad)
                with self.assertRaises(ValidationError):
                    coupon.full_clean()

        for good in (1, 99):
            with self.subTest(percent=good):
                coupon = self.coupon(code=f"P{good}", percent=good)
                self.assertEqual(coupon.percent, good)

    def test_min_order_amount_non_negative(self):
        """min_order_amount must be >= 0 via DB constraint."""
        coupon = Coupon(
            code="MIN0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            min_order_amount=-1,
            is_active=True,
        )
        # DB constraint check - IntegrityError on save
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_max_discount_amount_non_negative(self):
        """max_discount_amount must be >= 0 via DB constraint."""
        coupon = Coupon(
            code="MAX0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            max_discount_amount=-1000,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_max_uses_constraint(self):
        """max_uses must be positive via DB constraint."""
        coupon = Coupon(
            code="MU0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            max_uses=0,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_max_uses_per_user_constraint(self):
        """max_uses_per_user must be positive via DB constraint."""
        coupon = Coupon(
            code="MUU0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            max_uses_per_user=0,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_start_before_end(self):
        """ends_at must be after starts_at or null."""
        now = timezone.now()
        # end before start should fail at DB level
        coupon = Coupon(
            code="BAD_TIMES",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            starts_at=now + timedelta(days=1),
            ends_at=now,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

        # Only start is ok
        coupon2 = Coupon(
            code="START_ONLY",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            starts_at=now + timedelta(days=1),
            is_active=True,
        )
        coupon2.save()

        # Only end is ok
        coupon3 = Coupon(
            code="END_ONLY",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            ends_at=now + timedelta(days=1),
            is_active=True,
        )
        coupon3.save()

    def test_active_false_preserves_data(self):
        """is_active=False should preserve all data."""
        coupon = self.coupon(is_active=False)
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)
        self.assertEqual(coupon.used_count, 0)

    def test_coupon_str(self):
        """String representation."""
        item = self.coupon(code="MYCODE10")
        self.assertEqual(str(item), "MYCODE10 (فروشنده)")

    def test_coupon_order_target_no_target_fields(self):
        """Order target should not have store/product/category filled."""
        coupon = Coupon(
            code="ORDER0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        coupon.full_clean()
        coupon.save()
        self.assertIsNone(coupon.target_store)
        self.assertIsNone(coupon.target_product)
        self.assertIsNone(coupon.target_category)

    def test_coupon_store_target_has_store(self):
        """Store target must have target_store filled."""
        coupon = Coupon(
            code="STORE0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.STORE,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        # Store target constraint violated - IntegrityError on save
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_coupon_product_target_has_product(self):
        """Product target must have target_product filled."""
        coupon = Coupon(
            code="PRODUCT0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.PRODUCT,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_coupon_category_target_has_category(self):
        """Category target must have target_category filled."""
        coupon = Coupon(
            code="CATEGORY0",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.CATEGORY,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            coupon.save()

    def test_coupon_code_normalization_uppercase(self):
        """Coupon code should normalize to uppercase."""
        Coupon.objects.create(
            code="UPPER10",
            scope=Coupon.Scope.STORE,
            store=self.store,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        # Code stored as uppercase
        coupon = Coupon.objects.get(code="UPPER10")
        self.assertEqual(coupon.code, "UPPER10")

    def test_coupon_platform_scope_no_store(self):
        """Platform scope coupon should allow store=None."""
        coupon = Coupon(
            code="PLAT0",
            scope=Coupon.Scope.PLATFORM,
            store=None,
            created_by=self.owner,
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
            is_active=True,
        )
        coupon.full_clean()
        coupon.save()
        self.assertIsNone(coupon.store)
        self.assertEqual(coupon.scope, Coupon.Scope.PLATFORM)