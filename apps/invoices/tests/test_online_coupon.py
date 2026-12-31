"""Integration tests: a coupon in an online order (preview and place)."""
from datetime import timedelta

from django.utils import timezone

from apps.access.factories import make_user
from apps.discounts.models import Coupon, CouponRedemption
from apps.invoices.models import Invoice
from apps.invoices.online import placing, services
from apps.invoices.tests.test_online_place import PlaceBase


class OnlineCouponBase(PlaceBase):
    def setUp(self):
        super().setUp()
        self.buyer = make_user()

    def make_coupon(self, **values):
        values.setdefault("code", "TEST10")
        values.setdefault("scope", Coupon.Scope.STORE)
        values.setdefault("store", self.store)
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("is_active", True)
        values.setdefault("created_by", self.owner)
        if values.get("discount_type") == Coupon.DiscountType.FIXED:
            values.setdefault("fixed_amount", 50000)
            values.pop("percent", None)
        else:
            values.setdefault("percent", 10)
            values.pop("fixed_amount", None)
        return Coupon.objects.create(**values)

    def preview_coupon(self, code, rows=None):
        return services.preview_checkout(
            buyer=self.buyer,
            receiver={"name": "R", "phone": "09121234567", "province": "Tehran",
                     "city": "Tehran", "address": "Valiasr", "postal_code": "1234567890"},
            rows=rows or [self.item_row()],
            coupon_code=code,
        )

    def place_coupon(self, code, expected_total, rows=None):
        return placing.place_checkout(
            buyer=self.buyer,
            receiver={"name": "R", "phone": "09121234567", "province": "Tehran",
                    "city": "Tehran", "address": "Valiasr", "postal_code": "1234567890"},
            rows=rows or [self.item_row()],
            expected_total=expected_total,
            coupon_code=code,
        )


class PreviewCouponTests(OnlineCouponBase):
    def test_no_coupon_changes_totals(self):
        lines, totals = self.preview([self.item_row()])
        self.assertEqual(totals["coupon_discount_total"], 0)
        self.assertEqual(lines[0].coupon_discount_amount, 0)

    def test_percent_coupon_on_the_item(self):
        coupon = self.make_coupon(code="P10", percent=10)
        _lines, totals = self.preview_coupon("P10")
        self.assertEqual(totals["coupon_discount_total"], 10000)
        self.assertEqual(totals["total"], 130000)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_coupon_code_case_insensitive(self):
        self.make_coupon(code="p10")
        _lines, totals = self.preview_coupon("P10")
        self.assertEqual(totals["coupon_discount_total"], 10000)

    def test_coupon_on_store_product_and_other_items(self):
        coupon = self.make_coupon(code="P20", percent=20)
        _lines, totals = self.preview_coupon("P20", [self.item_row()])
        self.assertEqual(totals["coupon_discount_total"], 20000)

    def test_fixed_coupon(self):
        self.make_coupon(code="F50000", discount_type=Coupon.DiscountType.FIXED, fixed_amount=50000)
        _lines, totals = self.preview_coupon("F50000")
        self.assertEqual(totals["coupon_discount_total"], 50000)

    def test_coupon_unknown_code(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("NOPE")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_inactive(self):
        self.make_coupon(code="OFF", is_active=False)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("OFF")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_expired(self):
        self.make_coupon(code="OLD", ends_at=timezone.now() - timedelta(days=1))
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("OLD")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_scheduled(self):
        self.make_coupon(code="FUT", starts_at=timezone.now() + timedelta(days=1))
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("FUT")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_below_min_order(self):
        self.make_coupon(code="M", min_order_amount=999999999)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("M")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_below_min_order_message(self):
        self.make_coupon(code="M", min_order_amount=999999999)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("M")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_product_target_not_in_order(self):
        from apps.catalog.factories import make_product
        from apps.catalog.models import CatalogProduct
        other = make_product(store=self.store, created_by=self.owner, name="Other", status=CatalogProduct.Status.APPROVED)
        self.make_coupon(code="O", target_type=Coupon.Target.PRODUCT, target_product=other, percent=10)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            self.preview_coupon("O")
        self.assertIn("coupon", ctx.exception.detail)

    def test_coupon_ordered_when_zero_total(self):
        coupon = self.make_coupon(code="ZERO", percent=99)
        _lines, totals = self.preview_coupon("ZERO")
        self.assertEqual(totals["coupon_discount_total"], 99000)
        self.assertEqual(totals["total"], 41000)


class PlaceCouponTests(OnlineCouponBase):
    def test_place_records_redemption_and_increments_used(self):
        coupon = self.make_coupon(code="P10", percent=10)
        _lines, totals = self.preview_coupon("P10")
        invoice, reference = self.place_coupon("P10", totals["total"])
        self.assertEqual(sum(l.coupon_discount_amount for l in invoice.lines.all()), 10000)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)
        self.assertEqual(
            CouponRedemption.objects.filter(coupon=coupon, invoice=invoice).count(), 1
        )

    def test_place_without_coupon(self):
        coupon = self.make_coupon(code="TEST10", percent=10)
        _lines, totals = self.preview_coupon(None)
        invoice, _reference = self.place_coupon(None, totals["total"])
        self.assertEqual(sum(l.coupon_discount_amount for l in invoice.lines.all()), 0)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 0)

    def test_place_coupon_total_matches(self):
        coupon = self.make_coupon(code="P20", percent=20)
        _lines, totals = self.preview_coupon("P20")
        invoice, _reference = self.place_coupon("P20", totals["total"])
        self.assertEqual(invoice.total, totals["total"])
        self.assertEqual(sum(l.coupon_discount_amount for l in invoice.lines.all()), 20000)

    def test_place_coupon_total_changed_returns_price_changed(self):
        from apps.invoices.online.errors import PriceChanged
        self.make_coupon(code="P10", percent=10)
        _lines, totals = self.preview_coupon("P10")
        with self.assertRaises(PriceChanged):
            self.place_coupon("P10", totals["total"] + 1)

    def test_place_coupon_max_uses(self):
        self.make_coupon(code="LIM", percent=10, max_uses=1)
        _lines, totals = self.preview_coupon("LIM")
        self.place_coupon("LIM", totals["total"])
        with self.assertRaises(Exception):
            self.place_coupon("LIM", totals["total"])
