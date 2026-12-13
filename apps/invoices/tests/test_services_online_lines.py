"""Tests of issue_invoice for online invoices: sellers and tax."""
from decimal import Decimal

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.invoices.tests.test_services_online import OnlineBase
from apps.pricing.models import StorePricingSettings

ROW = "\u0631\u062f\u06cc\u0641"


class OnlineLineTests(OnlineBase):
    def test_online_rate_of_the_seller_is_used(self):
        tax_class = self.tax_class("9", online="20")
        variant = self.make_item(tax_class=tax_class)
        invoice = self.issue_online([self.online_line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("20.00"))
        self.assertEqual(invoice.tax_total, 20000)
        self.assertEqual(invoice.total, 120000)

    def test_default_tax_class_of_the_seller_is_used(self):
        StorePricingSettings.objects.create(
            store=self.store,
            default_tax_class=self.tax_class("9", online="20"),
        )
        variant = self.make_item()
        invoice = self.issue_online([self.online_line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("20.00"))

    def test_store_setting_prices_include_tax_is_ignored(self):
        StorePricingSettings.objects.create(
            store=self.store, prices_include_tax=True
        )
        variant = self.make_item(tax_class=self.tax_class("10", "20"))
        invoice = self.issue_online([self.online_line(variant)])
        self.assertEqual(invoice.total, 120000)

    def test_prices_include_tax_option(self):
        variant = self.make_item(tax_class=self.tax_class("10", "20"))
        line = self.online_line(variant, unit_price=120000)
        invoice = self.issue_online([line], prices_include_tax=True)
        self.assertEqual(invoice.total, 120000)
        self.assertEqual(invoice.tax_total, 20000)
        self.assertEqual(invoice.subtotal, 100000)

    def test_two_sellers_on_one_invoice(self):
        _owner, other = make_store()
        first = self.make_item(tax_class=self.tax_class("9", online="20"))
        second = self.make_item(
            store=other,
            tax_class=self.tax_class("5", online="8", store=other),
        )
        invoice = self.issue_online(
            [
                self.online_line(first),
                self.online_line(second, other, 200000),
            ]
        )
        lines = list(invoice.lines.order_by("position"))
        self.assertEqual([x.seller_store for x in lines], [self.store, other])
        self.assertEqual(lines[1].seller_store_name, other.name)
        self.assertEqual([x.tax_amount for x in lines], [20000, 16000])
        self.assertEqual(invoice.tax_total, 36000)
        self.assertEqual(invoice.total, 336000)
        self.assertEqual(invoice.subtotal, 300000)

    def test_item_the_seller_does_not_sell_is_rejected(self):
        _owner, other = make_store()
        loose = make_variant(
            make_product(created_by=self.actor, store=self.store)
        )
        foreign = self.make_item(store=other)
        for variant in (loose, foreign):
            with self.subTest(variant=variant.pk):
                messages = self.reject_online(
                    "lines", [self.online_line(variant)]
                )
                self.assertEqual(len(messages), 1)
                self.assertEqual(messages[0].split(":")[0], f"{ROW} 1")

    def test_inactive_store_product_is_accepted_online(self):
        variant = self.make_item(is_active=False, online_enabled=False)
        invoice = self.issue_online([self.online_line(variant)])
        self.assertEqual(invoice.lines.count(), 1)

    def test_platform_item_without_a_seller_has_no_tax(self):
        loose = make_variant(
            make_product(created_by=self.actor, store=self.store)
        )
        invoice = self.issue_online([self.line(loose)])
        line = invoice.lines.get()
        self.assertIsNone(line.seller_store)
        self.assertEqual(line.seller_store_name, "")
        self.assertEqual(line.sku, "")
        self.assertEqual((invoice.tax_total, invoice.total), (0, 100000))