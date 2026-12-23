"""Tests that the preview is the invoice that is really issued."""
from decimal import Decimal

from apps.catalog.models import StoreProduct
from apps.invoices import rules
from apps.invoices import services as invoice_services
from apps.invoices.tests.test_online_preview import PreviewBase
from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.models import PlatformShippingSettings

FIELDS = (
    "variant_id",
    "seller_store_id",
    "warehouse_id",
    "quantity",
    "unit_price",
    "discount_amount",
    "tax_percent",
    "tax_amount",
    "line_total",
    "product_name",
    "seller_store_name",
)


class MatchBase(PreviewBase):
    """Helpers: preview a list of wishes, then really issue them."""

    def taxed(self, variant, store=None, online="10"):
        store = store or self.store
        tax_class = make_tax_class(store)
        make_tax_rate(
            tax_class,
            rate_percent_in_store=Decimal("9"),
            rate_percent_online=Decimal(online),
        )
        StoreProduct.objects.filter(store=store, variant=variant).update(
            tax_class=tax_class
        )

    def second_seller(self, price="50000"):
        owner, other, wh = self.other_seller()
        variant = self.offer(store=other, owner=owner, price=price)
        self.put(variant, 5, warehouse=wh, owner=other)
        return variant, other, wh

    def both(self, wanted):
        """wanted: (variant, store, warehouse, quantity, price) tuples.

        Returns the preview lines, the preview totals and the invoice.
        """
        rows = [self.item_row(v, s, q) for v, s, _w, q, _p in wanted]
        lines, totals = self.preview(rows)
        invoice = invoice_services.issue_invoice(
            actor=self.buyer,
            kind=rules.KIND_ONLINE,
            store=None,
            buyer=self.buyer,
            receiver=dict(self.receiver),
            lines=[
                {
                    "variant": v,
                    "seller_store": s,
                    "warehouse": w,
                    "quantity": q,
                    "unit_price": p,
                }
                for v, s, w, q, p in wanted
            ],
            prices_include_tax=invoice_services.ONLINE_PRICES_INCLUDE_TAX,
            charge_shipping=True,
        )
        invoice.refresh_from_db()
        return lines, totals, invoice

    def assert_same(self, lines, totals, invoice):
        for key, value in totals.items():
            self.assertEqual(getattr(invoice, key), value, key)
        saved = list(invoice.lines.order_by("position"))
        self.assertEqual(len(saved), len(lines))
        for line, row in zip(lines, saved):
            for name in FIELDS:
                self.assertEqual(
                    getattr(line, name), getattr(row, name), name
                )


class PreviewMatchTests(MatchBase):
    def test_one_seller_with_tax(self):
        self.taxed(self.variant)
        wanted = [(self.variant, self.store, self.warehouse, 2, 100000)]
        lines, totals, invoice = self.both(wanted)
        self.assert_same(lines, totals, invoice)
        self.assertGreater(totals["tax_total"], 0)
        self.assertEqual(totals["shipping_total"], 40000)

    def test_two_sellers_with_different_tax(self):
        self.taxed(self.variant)
        second, other, wh = self.second_seller()
        self.taxed(second, other, online="5")
        wanted = [
            (self.variant, self.store, self.warehouse, 1, 100000),
            (second, other, wh, 2, 50000),
        ]
        lines, totals, invoice = self.both(wanted)
        self.assert_same(lines, totals, invoice)
        self.assertEqual(totals["shipping_total"], 80000)

    def test_free_shipping_of_one_seller(self):
        PlatformShippingSettings.objects.filter(pk=1).update(
            free_threshold_rial=150000
        )
        second, other, wh = self.second_seller()
        wanted = [
            (self.variant, self.store, self.warehouse, 2, 100000),
            (second, other, wh, 1, 50000),
        ]
        lines, totals, invoice = self.both(wanted)
        self.assert_same(lines, totals, invoice)
        self.assertEqual(totals["shipping_total"], 40000)

    def test_same_variant_on_two_rows(self):
        wanted = [
            (self.variant, self.store, self.warehouse, 3, 100000),
            (self.variant, self.store, self.warehouse, 4, 100000),
        ]
        lines, totals, invoice = self.both(wanted)
        self.assert_same(lines, totals, invoice)
        self.assertEqual(totals["subtotal"], 700000)