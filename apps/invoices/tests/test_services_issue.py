"""Tests of issue_invoice for store invoices: amounts, tax, snapshots."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.factories import make_unit
from apps.catalog.models import CatalogProduct
from apps.invoices import rules
from apps.invoices.tests.issue_base import IssueBase
from apps.pricing.factories import make_tax_class
from apps.pricing.models import StorePricingSettings
from apps.stores.models import Store


class IssueAmountTests(IssueBase):
    def test_tax_is_added_on_top_of_the_price(self):
        variant = self.make_item(tax_class=self.tax_class("10"))
        invoice = self.issue([self.line(variant, 2, 500000)])
        line = invoice.lines.get()
        self.assertEqual(line.quantity, Decimal("2.000"))
        self.assertEqual(line.tax_percent, Decimal("10.00"))
        self.assertEqual(line.tax_amount, 100000)
        self.assertEqual(line.line_total, 1100000)
        parts = (
            invoice.subtotal,
            invoice.discount_total,
            invoice.tax_total,
            invoice.total,
        )
        self.assertEqual(parts, (1000000, 0, 100000, 1100000))
        self.assertEqual(invoice.number, 1)

    def test_prices_that_include_tax(self):
        StorePricingSettings.objects.create(
            store=self.store, prices_include_tax=True
        )
        variant = self.make_item(tax_class=self.tax_class("10"))
        invoice = self.issue([self.line(variant, 2, 550000)])
        self.assertEqual(invoice.total, 1100000)
        self.assertEqual(invoice.tax_total, 100000)
        self.assertEqual(invoice.subtotal, 1000000)

    def test_discount_reduces_the_taxable_amount(self):
        variant = self.make_item(tax_class=self.tax_class("10"))
        line = self.line(variant, 2, 500000, discount_amount=100000)
        invoice = self.issue([line])
        self.assertEqual(invoice.lines.get().discount_amount, 100000)
        self.assertEqual(invoice.discount_total, 100000)
        self.assertEqual(invoice.tax_total, 90000)
        self.assertEqual(invoice.total, 990000)
        self.assertEqual(invoice.subtotal, 1000000)

    def test_two_lines_are_summed_in_order(self):
        taxed = self.make_item(tax_class=self.tax_class("10"))
        plain = self.make_item()
        invoice = self.issue(
            [self.line(taxed, 2, 500000), self.line(plain, 1, 300000)]
        )
        positions = list(invoice.lines.values_list("position", flat=True))
        self.assertEqual(positions, [1, 2])
        self.assertEqual(invoice.tax_total, 100000)
        self.assertEqual(invoice.total, 1400000)
        self.assertEqual(invoice.subtotal, 1300000)

    def test_default_tax_class_of_the_store_is_used(self):
        StorePricingSettings.objects.create(
            store=self.store, default_tax_class=self.tax_class("10")
        )
        variant = self.make_item()
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("10.00"))
        self.assertEqual(invoice.total, 110000)

    def test_tax_class_of_the_product_wins_over_the_default(self):
        StorePricingSettings.objects.create(
            store=self.store, default_tax_class=self.tax_class("10")
        )
        variant = self.make_item(tax_class=self.tax_class("5"))
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("5.00"))
        self.assertEqual(invoice.total, 105000)

    def test_no_tax_class_means_no_tax(self):
        variant = self.make_item()
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("0.00"))
        self.assertEqual((invoice.tax_total, invoice.total), (0, 100000))

    def test_tax_class_without_a_rate_means_no_tax(self):
        variant = self.make_item(tax_class=make_tax_class(self.store))
        invoice = self.issue([self.line(variant)])
        self.assertEqual((invoice.tax_total, invoice.total), (0, 100000))

    def test_in_store_invoice_uses_the_in_store_rate(self):
        tax_class = self.tax_class("9", online="20")
        variant = self.make_item(tax_class=tax_class)
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().tax_percent, Decimal("9.00"))

    def test_tax_rate_is_taken_at_the_issue_time(self):
        variant = self.make_item(tax_class=self.tax_class("10"))
        past = timezone.now() - timedelta(days=1)
        invoice = self.issue([self.line(variant)], issued_at=past)
        self.assertEqual(invoice.tax_total, 0)
        self.assertEqual(invoice.issued_at, past)

    def test_decimal_quantity_needs_a_unit_that_allows_it(self):
        decimal_item = self.make_item(unit=make_unit(allows_decimal=True))
        invoice = self.issue([self.line(decimal_item, "1.5", 100000)])
        self.assertEqual(invoice.lines.get().quantity, Decimal("1.500"))
        self.assertEqual(invoice.total, 150000)
        whole_item = self.make_item(unit=make_unit(allows_decimal=False))
        no_unit_item = self.make_item()
        for variant in (whole_item, no_unit_item):
            with self.subTest(variant=variant.pk):
                with self.assertRaises(ValidationError) as ctx:
                    self.issue([self.line(variant, "1.5")])
                self.assertEqual(list(ctx.exception.detail), ["lines"])


class IssueSnapshotTests(IssueBase):
    def test_store_invoice_header(self):
        variant = self.make_item()
        before = timezone.now()
        invoice = self.issue([self.line(variant)])
        invoice.refresh_from_db()
        self.assertEqual(invoice.kind, rules.KIND_SALE)
        self.assertEqual(invoice.issuer_type, rules.ISSUER_STORE)
        self.assertEqual(invoice.status, rules.STATUS_ISSUED)
        self.assertEqual(invoice.store, self.store)
        self.assertIsNone(invoice.warehouse)
        self.assertEqual(invoice.lines.get().warehouse, self.warehouse)
        self.assertEqual(invoice.created_by, self.actor)
        self.assertIsNone(invoice.party)
        self.assertIsNone(invoice.buyer)
        self.assertGreaterEqual(invoice.issued_at, before)
        blank = (
            "counterparty_name",
            "counterparty_phone",
            "buyer_name",
            "buyer_phone",
            "shipping_method",
            "payment_method",
            "delivery_province",
            "delivery_city",
            "delivery_address",
            "delivery_postal_code",
        )
        for field in blank:
            with self.subTest(field=field):
                self.assertEqual(getattr(invoice, field), "")

    def test_names_and_identity_are_frozen_copies(self):
        Store.objects.filter(pk=self.store.pk).update(
            address="Addr 1", postal_code="1234567890"
        )
        self.store.refresh_from_db()
        variant = self.make_item(
            unit=make_unit(name="Box"),
            name="Phone",
            variant_name="Red",
            sku="SKU-1",
        )
        invoice = self.issue([self.line(variant)])
        line = invoice.lines.get()
        self.assertEqual(line.product_name, "Phone")
        self.assertEqual(line.variant_name, "Red")
        self.assertEqual(line.sku, "SKU-1")
        self.assertEqual(line.unit_name, "Box")
        self.assertEqual(line.seller_store, self.store)
        self.assertEqual(line.seller_store_name, self.store.name)
        self.assertEqual(invoice.issuer_name, self.store.name)
        self.assertEqual(invoice.issuer_address, "Addr 1")
        self.assertEqual(invoice.issuer_phone, self.store.phone_number)
        self.assertEqual(invoice.issuer_postal_code, "1234567890")

        old_name = self.store.name
        Store.objects.filter(pk=self.store.pk).update(name="Renamed")
        CatalogProduct.objects.filter(pk=variant.product_id).update(
            name="Other"
        )
        invoice.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual(invoice.issuer_name, old_name)
        self.assertEqual(line.seller_store_name, old_name)
        self.assertEqual(line.product_name, "Phone")