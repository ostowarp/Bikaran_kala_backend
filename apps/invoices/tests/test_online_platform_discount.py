"""Tests of the platform discount in an online order."""
from datetime import timedelta

from django.utils import timezone

from apps.catalog.models import CatalogProduct, Category
from apps.discounts.models import PlatformDiscount
from apps.invoices.online.errors import PriceChanged
from apps.invoices.tests import test_online_discount as base
from apps.pricing.models import PlatformShippingSettings

Target = PlatformDiscount.Target


class PlatformBase(base.DiscountBase):
    def platform(self, percent=20, target=Target.ALL, **values):
        values.setdefault("created_by", self.owner)
        return PlatformDiscount.objects.create(
            target_type=target, percent=percent, **values
        )

    @staticmethod
    def shelf(name, parent=None):
        return Category.objects.create(name=name, slug=name, parent=parent)

    def put_in(self, category):
        pk = self.variant.product_id
        CatalogProduct.objects.filter(pk=pk).update(category=category)

    def assert_no_platform(self, target=Target.ALL, **values):
        self.platform(20, target, **values)
        lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].discount_amount, 0)
        self.assertEqual(totals["discount_total"], 0)
        self.assertEqual(totals["total"], 240000)


class PreviewPlatformTests(PlatformBase):
    def test_percent_on_all_products(self):
        self.platform(20)
        lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].unit_price, 100000)
        self.assertEqual(lines[0].discount_amount, 40000)
        self.assertEqual(lines[0].line_total, 160000)
        self.assertEqual(
            totals,
            {
                "subtotal": 200000,
                "discount_total": 40000,
                "tax_total": 0,
                "shipping_total": 40000,
                "total": 200000,
            },
        )

    def test_percent_on_the_catalog_product(self):
        product = self.variant.product
        self.platform(10, Target.PRODUCT, catalog_product=product)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 10000)

    def test_percent_on_the_category(self):
        root = self.shelf("root")
        self.put_in(root)
        self.platform(15, Target.CATEGORY, category=root)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 15000)

    def test_percent_on_a_parent_category(self):
        root = self.shelf("root")
        child = self.shelf("child", root)
        self.put_in(child)
        self.platform(10, Target.CATEGORY, category=root)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 10000)

    def test_other_category_gives_nothing(self):
        self.put_in(self.shelf("root"))
        other = self.shelf("other")
        self.assert_no_platform(Target.CATEGORY, category=other)

    def test_inactive_discount_gives_nothing(self):
        self.assert_no_platform(is_active=False)

    def test_expired_discount_gives_nothing(self):
        past = timezone.now() - timedelta(hours=1)
        self.assert_no_platform(ends_at=past)

    def test_discount_not_started_gives_nothing(self):
        future = timezone.now() + timedelta(days=1)
        self.assert_no_platform(starts_at=future)

    def test_seller_percent_wins_when_higher(self):
        self.discount(30)
        self.platform(10)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 30000)

    def test_platform_percent_wins_when_higher(self):
        self.discount(10)
        self.platform(40)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 40000)

    def test_equal_percents_are_not_added(self):
        self.discount(20)
        self.platform(20)
        lines, _totals = self.preview([self.item_row()])
        self.assertEqual(lines[0].discount_amount, 20000)

    def test_several_rows_and_sellers(self):
        second, other = self.second_seller()
        self.platform(50)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        lines, totals = self.preview(rows)
        first = self.line_of(lines, self.store)
        last = self.line_of(lines, other)
        self.assertEqual(first.discount_amount, 50000)
        self.assertEqual(last.discount_amount, 50000)
        self.assertEqual(totals["subtotal"], 200000)
        self.assertEqual(totals["discount_total"], 100000)
        self.assertEqual(totals["shipping_total"], 80000)
        self.assertEqual(totals["total"], 180000)

    def test_free_shipping_is_judged_after_the_discount(self):
        PlatformShippingSettings.objects.filter(pk=1).update(
            free_threshold_rial=150000
        )
        rows = [self.item_row(quantity=2)]
        _lines, totals = self.preview(rows)
        self.assertEqual(totals["shipping_total"], 0)
        self.platform(30)
        _lines, totals = self.preview(rows)
        self.assertEqual(totals["discount_total"], 60000)
        self.assertEqual(totals["shipping_total"], 40000)
        self.assertEqual(totals["total"], 180000)


class PlacePlatformTests(PlatformBase):
    def test_order_is_saved_with_the_discount(self):
        self.platform(20)
        rows = [self.item_row(quantity=2)]
        invoice, _reference = self.place(rows, total=200000)
        line = invoice.lines.get()
        self.assertEqual(line.unit_price, 100000)
        self.assertEqual(line.discount_amount, 40000)
        self.assertEqual(line.line_total, 160000)
        self.assertEqual(invoice.subtotal, 200000)
        self.assertEqual(invoice.discount_total, 40000)
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.total, 200000)
        self.assertEqual(self.left(), 8)

    def test_order_equals_the_preview(self):
        self.platform(30)
        rows = [self.item_row(quantity=3)]
        lines, totals = self.preview(rows)
        invoice, _reference = self.place(rows, total=totals["total"])
        saved = invoice.lines.get()
        self.assertEqual(saved.discount_amount, lines[0].discount_amount)
        self.assertEqual(invoice.discount_total, totals["discount_total"])
        self.assertEqual(invoice.total, totals["total"])

    def test_best_percent_is_saved(self):
        self.discount(10)
        self.platform(30)
        invoice, _reference = self.place([self.item_row()], total=110000)
        self.assertEqual(invoice.lines.get().discount_amount, 30000)
        self.assertEqual(invoice.discount_total, 30000)

    def test_old_total_without_the_discount_is_refused(self):
        self.platform(20)
        rows = [self.item_row(quantity=2)]
        with self.assertRaises(PriceChanged):
            self.place(rows, total=240000)
        self.assert_nothing_saved()

    def test_discount_made_after_the_preview_is_refused(self):
        rows = [self.item_row(quantity=2)]
        _lines, totals = self.preview(rows)
        self.platform(20)
        with self.assertRaises(PriceChanged):
            self.place(rows, total=totals["total"])
        self.assert_nothing_saved()