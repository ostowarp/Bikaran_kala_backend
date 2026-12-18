"""Tests of the manual (service) lines of create_sale_invoice."""
from decimal import Decimal

from apps.inventory.models import StockMovement
from apps.invoices import rules
from apps.invoices.tests.sale_create_base import ROW_WORD, SaleCreateBase
from apps.pricing.models import StorePricingSettings


def manual(name="Repair", quantity=1, unit_price=50000, **extra):
    """A raw manual line, as the body of the sale gives it."""
    return {
        "name": name,
        "quantity": quantity,
        "unit_price": unit_price,
        **extra,
    }


class ManualSaleTests(SaleCreateBase):
    def set_include_tax(self, value):
        StorePricingSettings.objects.update_or_create(
            store=self.store, defaults={"prices_include_tax": value}
        )

    def sale_out_count(self):
        return StockMovement.objects.filter(kind="sale_out").count()

    def assert_row_error(self, lines, row=1):
        detail = self.rejected(lines)
        text = " ".join(str(item) for item in detail["lines"])
        self.assertIn(f"{ROW_WORD} {row}:", text)
        self.assert_nothing_sold()

    def test_service_only_sale(self):
        invoice = self.sell([manual()])
        line = invoice.lines.get()
        self.assertEqual(invoice.kind, rules.KIND_SALE)
        self.assertEqual(invoice.number, 1)
        self.assertIsNone(line.variant_id)
        self.assertIsNone(line.warehouse_id)
        self.assertEqual(line.product_name, "Repair")
        self.assertEqual(line.seller_store_id, self.store.pk)
        self.assertEqual(line.seller_store_name, self.store.name)
        self.assertEqual(line.quantity, Decimal("1"))
        self.assertEqual(line.unit_price, 50000)
        self.assertEqual(line.discount_amount, 0)
        self.assertEqual(line.tax_amount, 0)
        self.assertEqual(line.line_total, 50000)
        for field in ("variant_name", "sku", "barcode", "unit_name"):
            self.assertEqual(getattr(line, field), "", field)
        self.assertEqual(invoice.subtotal, 50000)
        self.assertEqual(invoice.total, 50000)

    def test_service_only_sale_touches_no_stock(self):
        variant = self.make_sellable(price="100000", stock="10")
        before = StockMovement.objects.count()
        self.sell([manual(quantity=5)])
        self.assertEqual(StockMovement.objects.count(), before)
        self.assertEqual(self.sale_out_count(), 0)
        self.assertEqual(self.stock_of(variant), Decimal("10"))

    def test_service_with_goods(self):
        variant = self.make_sellable(price="100000", stock="10")
        invoice = self.sell([self.line(variant, 3), manual()])
        goods, service = list(invoice.lines.order_by("position"))
        self.assertEqual(goods.variant_id, variant.pk)
        self.assertEqual(goods.warehouse_id, self.warehouse.pk)
        self.assertIsNone(service.variant_id)
        self.assertIsNone(service.warehouse_id)
        self.assertEqual(invoice.total, 350000)
        self.assertEqual(self.stock_of(variant), Decimal("7"))
        self.assertEqual(self.sale_out_count(), 1)

    def test_service_before_goods(self):
        variant = self.make_sellable(price="100000", stock="10")
        invoice = self.sell([manual(), self.line(variant, 2)])
        first, second = list(invoice.lines.order_by("position"))
        self.assertIsNone(first.variant_id)
        self.assertEqual(second.variant_id, variant.pk)
        self.assertEqual(self.stock_of(variant), Decimal("8"))

    def test_tax_is_added_to_the_price(self):
        self.set_include_tax(False)
        invoice = self.sell([manual(tax_percent=9)])
        line = invoice.lines.get()
        self.assertEqual(line.tax_percent, Decimal("9"))
        self.assertEqual(line.tax_amount, 4500)
        self.assertEqual(line.line_total, 54500)
        self.assertEqual(invoice.tax_total, 4500)
        self.assertEqual(invoice.total, 54500)

    def test_tax_is_inside_the_price(self):
        self.set_include_tax(True)
        invoice = self.sell([manual(tax_percent=9)])
        line = invoice.lines.get()
        self.assertEqual(line.tax_amount, 4128)
        self.assertEqual(line.line_total, 50000)
        self.assertEqual(invoice.tax_total, 4128)
        self.assertEqual(invoice.subtotal, 45872)
        self.assertEqual(invoice.total, 50000)

    def test_unit_name_is_kept(self):
        invoice = self.sell([manual(unit_name="hour")])
        self.assertEqual(invoice.lines.get().unit_name, "hour")

    def test_decimal_quantity(self):
        invoice = self.sell([manual(quantity="1.5", unit_price=10000)])
        line = invoice.lines.get()
        self.assertEqual(line.quantity, Decimal("1.5"))
        self.assertEqual(line.line_total, 15000)

    def test_bad_rows_are_rejected(self):
        cases = {
            "no_price": {"name": "Repair", "quantity": 1},
            "no_quantity": {"name": "Repair", "unit_price": 1000},
            "zero_quantity": manual(quantity=0),
            "negative_price": manual(unit_price=-1),
            "huge_price": manual(unit_price=rules.MAX_UNIT_PRICE + 1),
            "over_cap": manual(
                quantity=20, unit_price=rules.MAX_UNIT_PRICE
            ),
            "empty_name": manual(name=""),
            "long_name": manual(name="x" * 256),
            "long_unit": manual(unit_name="x" * 101),
            "high_tax": manual(tax_percent="100.01"),
            "text_price": manual(unit_price="abc"),
        }
        for label, row in cases.items():
            with self.subTest(label):
                self.assert_row_error([row])

    def test_stock_error_counts_the_service_row(self):
        variant = self.make_sellable(price="100000", stock="1")
        self.assert_row_error([manual(), self.line(variant, 5)], row=2)

    def test_price_error_counts_the_service_row(self):
        variant = self.make_sellable(price=None, stock="5")
        self.assert_row_error([manual(), self.line(variant, 1)], row=2)

    def test_bad_service_row_cancels_the_goods(self):
        variant = self.make_sellable(price="100000", stock="10")
        rows = [self.line(variant, 2), manual(name="")]
        self.assert_row_error(rows, row=2)
        self.assertEqual(self.stock_of(variant), Decimal("10"))