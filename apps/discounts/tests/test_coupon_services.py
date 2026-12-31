"""Tests for coupon services."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store, make_user
from apps.catalog.factories import make_category, make_product, make_variant
from apps.discounts.models import Coupon, CouponRedemption
from apps.discounts.coupon_services import (
    CouponError,
    validate_and_calculate_coupon,
    apply_coupon,
    revoke_coupon_redemption,
    create_coupon,
    update_coupon,
)
from apps.invoices.models import Invoice
from apps.sellers.models import Seller


class CouponServicesTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.buyer = make_user()
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Test Product",
            status="approved",
        )
        self.variant = make_variant(self.product, name="Red", is_default=True)

    def _make_line(self, variant, store, total, unit_price=100000, quantity=1):
        return {
            "variant": variant,
            "seller_store": store,
            "line_total": total,
            "unit_price": unit_price,
            "quantity": quantity,
        }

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


class ValidateAndCalculateCouponTests(CouponServicesTestBase):
    def test_valid_percent_coupon_on_order(self):
        coupon = self.coupon(percent=20)
        lines = [self._make_line(self.variant, self.store, 200000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 200000)
        self.assertEqual(c, coupon)
        self.assertEqual(amount, 40000)  # 20% of 200000

    def test_valid_fixed_coupon_on_order(self):
        coupon = self.coupon(discount_type=Coupon.DiscountType.FIXED, fixed_amount=50000, percent=None)
        lines = [self._make_line(self.variant, self.store, 200000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 200000)
        self.assertEqual(amount, 50000)

    def test_coupon_code_case_insensitive(self):
        coupon = self.coupon(code="lowercase", percent=10)
        lines = [self._make_line(self.variant, self.store, 100000)]
        c, amount = validate_and_calculate_coupon("LOWERCASE", self.buyer, lines, 100000)
        self.assertEqual(c, coupon)

    def test_unknown_coupon_raises(self):
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon("NOTEXIST", self.buyer, lines, 100000)

    def test_inactive_coupon_raises(self):
        coupon = self.coupon(code="INACT", is_active=False)
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_expired_coupon_raises(self):
        coupon = self.coupon(code="EXP", ends_at=timezone.now() - timedelta(days=1))
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_future_coupon_raises(self):
        coupon = self.coupon(code="FUT", starts_at=timezone.now() + timedelta(days=1))
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_min_order_amount(self):
        coupon = self.coupon(min_order_amount=500000)
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError) as exc:
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)
        self.assertIn("حداقل مبلغ", str(exc.exception))

    def test_max_uses_exceeded(self):
        coupon = self.coupon(max_uses=1)
        Coupon.objects.filter(pk=coupon.pk).update(used_count=1)
        coupon.refresh_from_db()
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_max_uses_per_user_exceeded(self):
        coupon = self.coupon(max_uses_per_user=1)
        invoice = Invoice.objects.create(
            number=999,
            buyer=self.buyer,
            kind=Invoice.Kind.ONLINE,
            issuer_type=Invoice.IssuerType.PLATFORM,
            status=Invoice.Status.ISSUED,
            subtotal=10000,
            tax_total=0,
            shipping_total=0,
            discount_total=0,
            total=10000,
            created_by=self.owner,
            issuer_name="Test",
            counterparty_name="Buyer",
            counterparty_phone="09121234567",
            delivery_province="Tehran",
            delivery_city="Tehran",
            delivery_address="Test Address",
        )
        CouponRedemption.objects.create(
            coupon=coupon, invoice=invoice, buyer=self.buyer, discount_amount=10000
        )
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_target_store_match(self):
        coupon = self.coupon(target_type=Coupon.Target.STORE, target_store=self.store)
        lines = [self._make_line(self.variant, self.store, 100000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)
        self.assertEqual(amount, 10000)

    def test_target_store_mismatch_raises(self):
        _, other_store = make_store()
        coupon = self.coupon(target_type=Coupon.Target.STORE, target_store=other_store)
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_target_product_match(self):
        coupon = self.coupon(target_type=Coupon.Target.PRODUCT, target_product=self.product)
        lines = [self._make_line(self.variant, self.store, 100000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)
        self.assertEqual(amount, 10000)

    def test_target_product_mismatch_raises(self):
        other_product = make_product(store=self.store, created_by=self.owner, name="Other", status="approved")
        other_variant = make_variant(other_product, is_default=True)
        coupon = self.coupon(target_type=Coupon.Target.PRODUCT, target_product=other_product)
        lines = [self._make_line(self.variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_target_category_match(self):
        category = make_category(name="Test Category")
        product = make_product(
            store=self.store, created_by=self.owner, name="Cat Product", status="approved", category=category
        )
        variant = make_variant(product, is_default=True)
        coupon = self.coupon(target_type=Coupon.Target.CATEGORY, target_category=category)
        lines = [self._make_line(variant, self.store, 100000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)
        self.assertEqual(amount, 10000)

    def test_target_category_mismatch_raises(self):
        category = make_category(name="Cat A")
        other_category = make_category(name="Cat B")
        product = make_product(store=self.store, created_by=self.owner, name="Cat A Prod", status="approved", category=category)
        variant = make_variant(product, is_default=True)
        coupon = self.coupon(target_type=Coupon.Target.CATEGORY, target_category=other_category)
        lines = [self._make_line(variant, self.store, 100000)]
        with self.assertRaises(CouponError):
            validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)

    def test_fixed_amount_discount_capped_at_applicable_total(self):
        coupon = self.coupon(discount_type=Coupon.DiscountType.FIXED, fixed_amount=1000000, percent=None)
        lines = [self._make_line(self.variant, self.store, 50000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 50000)
        self.assertEqual(amount, 50000)

    def test_percent_discount_capped_at_max_discount_amount(self):
        coupon = self.coupon(percent=50, max_discount_amount=30000)
        lines = [self._make_line(self.variant, self.store, 200000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 200000)
        self.assertEqual(amount, 30000)  # Capped at 30000

    def test_platform_coupon(self):
        coupon = self.platform_coupon(percent=15)
        lines = [self._make_line(self.variant, self.store, 100000)]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 100000)
        self.assertEqual(amount, 15000)

    def test_multi_store_order_with_store_coupon(self):
        _, other_store = make_store()
        other_product = make_product(store=other_store, created_by=self.owner, name="Other", status="approved")
        other_variant = make_variant(other_product, is_default=True)
        coupon = self.coupon(target_type=Coupon.Target.STORE, target_store=self.store)
        lines = [
            self._make_line(self.variant, self.store, 100000),
            self._make_line(other_variant, other_store, 200000),
        ]
        c, amount = validate_and_calculate_coupon(coupon.code, self.buyer, lines, 300000)
        self.assertEqual(amount, 10000)  # Only 10% of 100000


class ApplyCouponTests(CouponServicesTestBase):
    def setUp(self):
        super().setUp()
        self.invoice = Invoice.objects.create(
            number=1,
            buyer=self.buyer,
            kind=Invoice.Kind.ONLINE,
            issuer_type=Invoice.IssuerType.PLATFORM,
            status=Invoice.Status.ISSUED,
            subtotal=200000,
            tax_total=0,
            shipping_total=0,
            discount_total=0,
            total=200000,
            created_by=self.owner,
            issuer_name="Test",
            counterparty_name="Buyer",
            counterparty_phone="09121234567",
            delivery_province="Tehran",
            delivery_city="Tehran",
            delivery_address="Test Address",
        )

    def test_apply_coupon_increments_used_count(self):
        coupon = self.coupon()
        original_count = coupon.used_count
        apply_coupon(self.buyer, self.invoice, coupon, 20000)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, original_count + 1)

    def test_apply_coupon_creates_redemption(self):
        coupon = self.coupon()
        apply_coupon(self.buyer, self.invoice, coupon, 20000)
        redemption = CouponRedemption.objects.get(coupon=coupon, invoice=self.invoice)
        self.assertEqual(redemption.buyer, self.buyer)
        self.assertEqual(redemption.discount_amount, 20000)

    def test_revoke_coupon_redemption_decrements_used_count(self):
        coupon = self.coupon()
        apply_coupon(self.buyer, self.invoice, coupon, 20000)
        redemption = CouponRedemption.objects.get(coupon=coupon)
        original_count = coupon.used_count
        revoke_coupon_redemption(redemption)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, original_count - 1)
        self.assertFalse(CouponRedemption.objects.filter(pk=redemption.pk).exists())


class CreateCouponTests(CouponServicesTestBase):
    def test_create_store_coupon(self):
        coupon = create_coupon(
            self.owner,
            Coupon.Scope.STORE,
            self.store,
            code="NEW10",
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
        )
        self.assertEqual(coupon.code, "NEW10")
        self.assertEqual(coupon.scope, Coupon.Scope.STORE)
        self.assertEqual(coupon.store, self.store)
        self.assertEqual(coupon.created_by, self.owner)

    def test_create_platform_coupon(self):
        coupon = create_coupon(
            self.owner,
            Coupon.Scope.PLATFORM,
            None,
            code="PLATNEW",
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.FIXED,
            fixed_amount=50000,
        )
        self.assertEqual(coupon.code, "PLATNEW")
        self.assertEqual(coupon.scope, Coupon.Scope.PLATFORM)
        self.assertIsNone(coupon.store)

    def test_create_duplicate_code_raises(self):
        self.coupon(code="EXISTING")
        with self.assertRaises(Exception) as exc:
            create_coupon(
                self.owner,
                Coupon.Scope.STORE,
                self.store,
                code="existing",
                target_type=Coupon.Target.ORDER,
                discount_type=Coupon.DiscountType.PERCENT,
                percent=10,
            )
        self.assertIn("code", str(exc.exception).lower())

    def test_code_normalized_to_uppercase(self):
        coupon = create_coupon(
            self.owner,
            Coupon.Scope.STORE,
            self.store,
            code="lowercase",
            target_type=Coupon.Target.ORDER,
            discount_type=Coupon.DiscountType.PERCENT,
            percent=10,
        )
        self.assertEqual(coupon.code, "LOWERCASE")


class UpdateCouponTests(CouponServicesTestBase):
    def test_update_percent(self):
        coupon = self.coupon(percent=10)
        update_coupon(coupon, self.owner, percent=20)
        coupon.refresh_from_db()
        self.assertEqual(coupon.percent, 20)

    def test_update_fixed_amount(self):
        coupon = self.coupon(discount_type=Coupon.DiscountType.FIXED, fixed_amount=10000, percent=None)
        update_coupon(coupon, self.owner, fixed_amount=20000)
        coupon.refresh_from_db()
        self.assertEqual(coupon.fixed_amount, 20000)

    def test_update_is_active(self):
        coupon = self.coupon(is_active=True)
        update_coupon(coupon, self.owner, is_active=False)
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)

    def test_update_ignores_disallowed_fields(self):
        coupon = self.coupon()
        update_coupon(coupon, self.owner, code="HACKED", store=None)
        coupon.refresh_from_db()
        self.assertEqual(coupon.code, "TEST10")
        self.assertEqual(coupon.store, self.store)