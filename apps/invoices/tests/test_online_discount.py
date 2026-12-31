"""Tests of the automatic marketplace discount in an online order."""
from datetime import timedelta

from django.utils import timezone

from apps.catalog.factories import make_variant
from apps.catalog.models import (
    StoreCategory,
    StoreProduct,
    StoreProductCategory,
)
from apps.core.models import AuditLog
from apps.discounts.models import Discount
from apps.discounts.price_queries import apply_percent
from apps.invoices.online import placing
from apps.invoices.online.errors import PriceChanged
from apps.invoices.tests.test_online_place import PlaceBase
from apps.pricing.models import PlatformShippingSettings


class DiscountBase(PlaceBase):
    def discount(self, percent=20, variant=None, store=None, **values):
        """A discount on one offer, or on the category in values."""
        store = store or self.store
        if "store_category" not in values:
            values["store_product"] = StoreProduct.objects.get(
                store=store, variant=variant or self.variant
            )
        return Discount.objects.create(
            store=store, created_by=self.owner, percent=percent, **values
        )

    @staticmethod
    def line_of(lines, store):
        return next(x for x in lines if x.seller_store_id == store.pk)

    def assert_no_discount(self, **values):
        self.discount(**values)
        lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].discount_amount, 0)
        self.assertEqual(totals["discount_total"], 0)
        self.assertEqual(totals["total"], 240000)


class PreviewDiscountTests(DiscountBase):
    def test_percent_on_the_item(self):
        self.discount(20)
        lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].unit_price, 100000)
        self.assertEqual(lines[0].discount_amount, 40000)
        self.assertEqual(lines[0].line_total, 160000)
        self.assertEqual(
            totals,
            {
                "subtotal": 200000,
                "discount_total": 40000,
                "coupon_discount_total": 0,
                "tax_total": 0,
                "shipping_total": 40000,
                "total": 200000,
            },
        )

    def test_percent_on_the_category_of_the_item(self):
        shelf = StoreCategory.objects.create(store=self.store, name="Shelf")
        StoreProductCategory.objects.create(
            store_product=StoreProduct.objects.get(variant=self.variant),
            store_category=shelf,
        )
        self.discount(10, store_category=shelf)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 10000)

    def test_category_without_the_item_gives_nothing(self):
        shelf = StoreCategory.objects.create(store=self.store, name="Shelf")
        self.assert_no_discount(store_category=shelf)

    def test_the_best_percent_wins(self):
        self.discount(10)
        self.discount(30)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 30000)

    def test_marketplace_and_all_channels_apply(self):
        self.discount(10, channel=Discount.Channel.MARKETPLACE)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 10000)
        self.discount(20, channel=Discount.Channel.ALL)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 20000)

    def test_store_online_channel_gives_nothing(self):
        self.assert_no_discount(channel=Discount.Channel.STORE_ONLINE)

    def test_expired_discount_gives_nothing(self):
        past = timezone.now() - timedelta(hours=1)
        self.assert_no_discount(ends_at=past)

    def test_discount_not_started_gives_nothing(self):
        future = timezone.now() + timedelta(days=1)
        self.assert_no_discount(starts_at=future)

    def test_inactive_discount_gives_nothing(self):
        self.assert_no_discount(is_active=False)

    def test_discount_of_another_offer_gives_nothing(self):
        other = self.offer()
        self.assert_no_discount(variant=other)

    def test_unit_discount_is_rounded_down(self):
        odd = self.offer(price="99999")
        self.put(odd, 5)
        self.discount(10, odd)
        lines, totals = self.preview([self.item_row(odd, quantity=3)])
        self.assertEqual(lines[0].discount_amount, 29997)
        self.assertEqual(lines[0].line_total, 3 * apply_percent(99999, 10))
        self.assertEqual(totals["total"], 310000)

    def test_offer_id_differs_from_variant_id(self):
        make_variant(self.variant.product, name="Spare")
        odd = self.offer(price="50000")
        self.put(odd, 5)
        offer = StoreProduct.objects.get(variant=odd)
        self.assertNotEqual(offer.pk, odd.pk)
        self.discount(40, odd)
        lines, _totals = self.preview([self.item_row(odd)])
        self.assertEqual(lines[0].discount_amount, 20000)

    def test_price_is_the_catalog_price_after_discount(self):
        self.discount(20)
        lines, _totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].line_total, 2 * apply_percent(100000, 20))

    def test_several_rows_and_sellers(self):
        second, other = self.second_seller()
        self.discount(50, second, other)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        lines, totals = self.preview(rows)
        first = self.line_of(lines, self.store)
        last = self.line_of(lines, other)
        self.assertEqual(first.discount_amount, 0)
        self.assertEqual(last.discount_amount, 50000)
        self.assertEqual(last.line_total, 50000)
        self.assertEqual(totals["subtotal"], 200000)
        self.assertEqual(totals["discount_total"], 50000)
        self.assertEqual(totals["shipping_total"], 80000)
        self.assertEqual(totals["total"], 230000)

    def test_free_shipping_is_judged_after_the_discount(self):
        PlatformShippingSettings.objects.filter(pk=1).update(
            free_threshold_rial=150000
        )
        rows = [self.item_row(quantity=2)]
        _lines, totals = self.preview(rows)
        self.assertEqual(totals["shipping_total"], 0)
        self.discount(30)
        _lines, totals = self.preview(rows)
        self.assertEqual(totals["discount_total"], 60000)
        self.assertEqual(totals["shipping_total"], 40000)
        self.assertEqual(totals["total"], 180000)

    def test_discount_sent_by_the_client_is_ignored(self):
        self.discount(20)
        row = self.item_row(quantity=2, unit_price=1, discount_amount=99)
        lines, _totals = self.preview([row])
        self.assertEqual(lines[0].unit_price, 100000)
        self.assertEqual(lines[0].discount_amount, 40000)


class PlaceDiscountTests(DiscountBase):
    def test_order_is_saved_with_the_discount(self):
        self.discount(20)
        rows = [self.item_row(quantity=2)]
        invoice, reference = self.place(rows, total=200000)
        line = invoice.lines.get()
        self.assertEqual(line.unit_price, 100000)
        self.assertEqual(line.discount_amount, 40000)
        self.assertEqual(line.line_total, 160000)
        self.assertEqual(invoice.subtotal, 200000)
        self.assertEqual(invoice.discount_total, 40000)
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.total, 200000)
        self.assertEqual(self.left(), 8)
        log = AuditLog.objects.get(action=placing.PAID)
        self.assertEqual(log.metadata["total"], 200000)
        self.assertEqual(log.metadata["payment_reference"], reference)

    def test_order_equals_the_preview(self):
        self.discount(30)
        rows = [self.item_row(quantity=3)]
        lines, totals = self.preview(rows)
        invoice, _reference = self.place(rows, total=totals["total"])
        saved = invoice.lines.get()
        self.assertEqual(saved.discount_amount, lines[0].discount_amount)
        self.assertEqual(invoice.discount_total, totals["discount_total"])
        self.assertEqual(invoice.total, totals["total"])

    def test_old_total_without_the_discount_is_refused(self):
        self.discount(20)
        rows = [self.item_row(quantity=2)]
        with self.assertRaises(PriceChanged):
            self.place(rows, total=240000)
        self.assert_nothing_saved()