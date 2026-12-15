"""Tests of create_sale_invoice."""
from decimal import Decimal

from apps.access.factories import make_store
from apps.inventory.models import StockMovement
from apps.inventory.placements.selectors import placed_total
from apps.inventory.placements.services import place_stock
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.sales.services import REFERENCE_TYPE
from apps.invoices.tests.sale_create_base import ROW_WORD, SaleCreateBase
from apps.parties.tests.base import make_party


class CreateSaleTests(SaleCreateBase):
    def test_sale_makes_the_invoice(self):
        variant = self.make_sellable(price="100000", stock="10")
        invoice = self.sell([self.line(variant, 3)])
        self.assertEqual(invoice.kind, rules.KIND_SALE)
        self.assertEqual(invoice.status, rules.STATUS_ISSUED)
        self.assertEqual(invoice.number, 1)
        self.assertEqual(invoice.store_id, self.store.pk)
        self.assertIsNone(invoice.warehouse_id)
        line = invoice.lines.get()
        self.assertEqual(line.warehouse_id, self.warehouse.pk)
        self.assertEqual(line.warehouse_name, self.warehouse.name)
        self.assertEqual(invoice.subtotal, 300000)
        self.assertEqual(invoice.lines.count(), 1)

    def test_sale_takes_stock_and_writes_movement(self):
        variant = self.make_sellable(price="100000", stock="10")
        invoice = self.sell([self.line(variant, 3)])
        self.assertEqual(self.stock_of(variant), Decimal("7"))
        move = StockMovement.objects.get(kind="sale_out")
        self.assertEqual(move.change, Decimal("-3"))
        self.assertEqual(move.quantity_after, Decimal("7"))
        self.assertEqual(move.reference_type, REFERENCE_TYPE)
        self.assertEqual(move.reference_id, str(invoice.pk))

    def test_price_comes_from_the_server(self):
        variant = self.make_sellable(price="123000", stock="10")
        row = self.line(variant, 2, unit_price=1)
        invoice = self.sell([row])
        self.assertEqual(invoice.subtotal, 246000)

    def test_discount_is_kept(self):
        variant = self.make_sellable(price="100000", stock="10")
        row = self.line(variant, 2, discount_amount=10000)
        invoice = self.sell([row])
        self.assertEqual(invoice.discount_total, 10000)

    def test_numbers_count_up(self):
        variant = self.make_sellable(stock="10")
        first = self.sell([self.line(variant)])
        second = self.sell([self.line(variant)])
        self.assertEqual((first.number, second.number), (1, 2))
        self.assertEqual(self.counter(), 2)

    def test_sale_without_customer(self):
        variant = self.make_sellable()
        invoice = self.sell([self.line(variant)])
        self.assertIsNone(invoice.party_id)

    def test_sale_with_customer(self):
        variant = self.make_sellable()
        customer = make_party(self.store)
        invoice = self.sell([self.line(variant)], party_id=customer.pk)
        self.assertEqual(invoice.party_id, customer.pk)

    def test_unplaced_units_go_first_then_the_places(self):
        variant = self.make_sellable(stock="10")
        item = self.item_of(variant)
        place = make_location(self.warehouse)
        place_stock(
            actor=self.actor,
            store=self.store,
            stock_item=item,
            location=place,
            quantity=Decimal("4"),
        )
        self.sell([self.line(variant, 8)])
        item = self.item_of(variant)
        self.assertEqual(item.quantity, Decimal("2"))
        self.assertEqual(placed_total(item), Decimal("2"))


class SaleShortageTests(SaleCreateBase):
    def test_short_line_cancels_the_sale(self):
        variant = self.make_sellable(stock="2")
        detail = self.rejected([self.line(variant, 5)])
        self.assertIn("lines", detail)
        self.assertEqual(self.stock_of(variant), Decimal("2"))
        self.assert_nothing_sold()

    def test_two_rows_of_one_variant_are_summed(self):
        variant = self.make_sellable(stock="5")
        rows = [self.line(variant, 3), self.line(variant, 3)]
        detail = self.rejected(rows)
        self.assertIn("lines", detail)
        self.assertEqual(self.stock_of(variant), Decimal("5"))
        self.assert_nothing_sold()

    def test_every_short_row_is_reported(self):
        first = self.make_sellable(stock="1")
        good = self.make_sellable(stock="5")
        third = self.make_sellable(stock="1")
        rows = [
            self.line(first, 3),
            self.line(good, 1),
            self.line(third, 3),
        ]
        texts = [str(t) for t in self.rejected(rows)["lines"]]
        self.assertEqual(len(texts), 2)
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} 1"))
        self.assertTrue(texts[1].startswith(f"{ROW_WORD} 3"))
        self.assert_nothing_sold()

    def test_good_row_is_not_taken_when_another_is_short(self):
        good = self.make_sellable(stock="10")
        short = self.make_sellable(stock="1")
        rows = [self.line(good, 2), self.line(short, 5)]
        self.rejected(rows)
        self.assertEqual(self.stock_of(good), Decimal("10"))
        self.assertEqual(self.stock_of(short), Decimal("1"))
        self.assert_nothing_sold()

    def test_variant_without_a_stock_row(self):
        variant = self.make_sellable(stock=None)
        texts = [str(t) for t in self.rejected([self.line(variant)])["lines"]]
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} 1"))
        self.assert_nothing_sold()


class SaleInputTests(SaleCreateBase):
    def test_warehouse_must_belong_to_the_store(self):
        variant = self.make_sellable()
        _owner, other = make_store()
        ids = {
            "central": make_warehouse(None, name="Central").pk,
            "other store": make_warehouse(other, name="Other").pk,
            "missing": 999999,
        }
        for name, pk in ids.items():
            with self.subTest(name):
                row = self.line(variant, warehouse_id=pk)
                detail = self.rejected([row])
                self.assertIn("lines", detail)
                first = str(detail["lines"][0])
                self.assertTrue(first.startswith(f"{ROW_WORD} 1"))
        self.assertEqual(self.stock_of(variant), Decimal("10"))
        self.assert_nothing_sold()

    def test_party_must_be_a_customer_of_the_store(self):
        variant = self.make_sellable()
        _owner, other = make_store()
        supplier = make_party(
            self.store, name="Sup", is_customer=False, is_supplier=True
        )
        ids = {
            "missing": 999999,
            "supplier": supplier.pk,
            "other store": make_party(other, name="Zed").pk,
        }
        for name, pk in ids.items():
            with self.subTest(name):
                detail = self.rejected([self.line(variant)], party_id=pk)
                self.assertIn("party_id", detail)
        self.assertEqual(self.stock_of(variant), Decimal("10"))
        self.assert_nothing_sold()

    def test_inactive_warehouse_is_refused(self):
        variant = self.make_sellable()
        self.warehouse.is_active = False
        self.warehouse.save()
        row = self.line(variant, warehouse_id=self.warehouse.pk)
        self.assertIn("lines", self.rejected([row]))
        self.assertEqual(self.stock_of(variant), Decimal("10"))
        self.assert_nothing_sold()

    def test_missing_sale_price_is_refused(self):
        variant = self.make_sellable(price=None, stock="10")
        detail = self.rejected([self.line(variant)])
        self.assertIn("lines", detail)
        self.assertEqual(self.stock_of(variant), Decimal("10"))
        self.assert_nothing_sold()