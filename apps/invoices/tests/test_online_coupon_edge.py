"""Edge case tests: cancellation revocation, idempotency, max uses."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.discounts.models import Coupon, CouponRedemption
from apps.invoices.models import Invoice
from apps.invoices.online import cancelling, idempotency, placing, services
from apps.invoices.tests.test_online_place import PlaceBase


class CouponEdgeBase(PlaceBase):
    def setUp(self):
        super().setUp()
        self.buyer = make_user()

    def make_coupon(self, **values):
        values.setdefault("code", "TEST10")
        values.setdefault("scope", Coupon.Scope.STORE)
        values.setdefault("store", self.store)
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("percent", 10)
        values.setdefault("is_active", True)
        values.setdefault("created_by", self.owner)
        return Coupon.objects.create(**values)

    def preview_coupon(self, code):
        return services.preview_checkout(
            buyer=self.buyer,
            receiver={
                "name": "R", "phone": "09121234567", "province": "Tehran",
                "city": "Tehran", "address": "Valiasr", "postal_code": "1234567890",
            },
            rows=[self.item_row()],
            coupon_code=code,
        )

    def place_coupon(self, code, expected_total):
        return placing.place_checkout(
            buyer=self.buyer,
            receiver={
                "name": "R", "phone": "09121234567", "province": "Tehran",
                "city": "Tehran", "address": "Valiasr", "postal_code": "1234567890",
            },
            rows=[self.item_row()],
            expected_total=expected_total,
            coupon_code=code,
        )


class CouponCancellationTests(CouponEdgeBase):
    def test_cancel_revokes_coupon_and_increments_uses_back(self):
        coupon = self.make_coupon(code="REVOKE", percent=10)
        _lines, totals = self.preview_coupon("REVOKE")
        invoice, _reference = self.place_coupon("REVOKE", totals["total"])
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)

        cancelling.cancel_order(buyer=self.buyer, invoice_id=invoice.pk)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 0)
        self.assertEqual(CouponRedemption.objects.filter(invoice=invoice).count(), 0)

    def test_cancel_twice_does_not_revoke_again(self):
        coupon = self.make_coupon(code="TWICE", percent=10)
        _lines, totals = self.preview_coupon("TWICE")
        invoice, _reference = self.place_coupon("TWICE", totals["total"])

        cancelling.cancel_order(buyer=self.buyer, invoice_id=invoice.pk)
        # Second cancel: nothing changes, used_count stays 0.
        cancelling.cancel_order(buyer=self.buyer, invoice_id=invoice.pk)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 0)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")


class CouponMaxUsesTests(CouponEdgeBase):
    def test_max_uses_blocks_second_place(self):
        self.make_coupon(code="LIM", percent=10, max_uses=1)
        _lines, totals = self.preview_coupon("LIM")
        self.place_coupon("LIM", totals["total"])
        with self.assertRaises(ValidationError):
            self.place_coupon("LIM", totals["total"])

    def test_max_uses_per_user_blocks(self):
        self.make_coupon(code="PER", percent=10, max_uses_per_user=1)
        _lines, totals = self.preview_coupon("PER")
        self.place_coupon("PER", totals["total"])
        with self.assertRaises(ValidationError):
            self.place_coupon("PER", totals["total"])

    def test_max_uses_reset_on_cancel(self):
        self.make_coupon(code="RES", percent=10, max_uses=1)
        _lines, totals = self.preview_coupon("RES")
        invoice, _reference = self.place_coupon("RES", totals["total"])
        cancelling.cancel_order(buyer=self.buyer, invoice_id=invoice.pk)
        # After revocation the same buyer may use it again.
        _lines, totals = self.preview_coupon("RES")
        self.place_coupon("RES", totals["total"])
        coupon = Coupon.objects.get(code="RES")
        self.assertEqual(coupon.used_count, 1)


class CouponIdempotencyTests(CouponEdgeBase):
    def test_place_with_same_idempotency_key_twice(self):
        coupon = self.make_coupon(code="IDEMP", percent=10)
        _lines, totals = self.preview_coupon("IDEMP")
        receiver = {
            "name": "R", "phone": "09121234567", "province": "Tehran",
            "city": "Tehran", "address": "Valiasr", "postal_code": "1234567890",
        }

        invoice1, _ref1, _replayed1 = idempotency.place_once(
            buyer=self.buyer, receiver=receiver, rows=[self.item_row()],
            expected_total=totals["total"], key="key-idemp", coupon_code="IDEMP",
        )
        invoice2, _ref2, replayed2 = idempotency.place_once(
            buyer=self.buyer, receiver=receiver, rows=[self.item_row()],
            expected_total=totals["total"], key="key-idemp", coupon_code="IDEMP",
        )
        self.assertEqual(invoice1.pk, invoice2.pk)
        self.assertTrue(replayed2)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)


class CouponCodeNormalizationTests(CouponEdgeBase):
    def test_code_uppercase_on_place(self):
        self.make_coupon(code="p10", percent=10)
        _lines, totals = self.preview_coupon("P10")
        invoice, _reference = self.place_coupon("p10", totals["total"])
        coupon = Coupon.objects.get(code="P10")
        self.assertEqual(coupon.used_count, 1)
