"""Sale lines that name their warehouse, and what is stored on them."""
from apps.inventory.models import StockMovement, Warehouse
from apps.inventory.stock.services import adjust_stock
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.tests.sale_create_base import ROW_WORD, SaleCreateBase


class LineBase(SaleCreateBase):
    """The store has two warehouses: Own and Back."""

    def setUp(self):
        super().setUp()
        self.back = make_warehouse(self.store, name="Back")

    def put(self, variant, warehouse, amount):
        adjust_stock(
            actor=self.actor,
            store=self.store,
            warehouse=warehouse,
            variant=variant,
            change=amount,
        )

    def named(self, variant, quantity, warehouse):
        return self.line(variant, quantity, warehouse_id=warehouse.pk)

    def assert_row_error(self, detail, number, index=0):
        """The error at index belongs to the row with this number."""
        text = str(detail["lines"][index])
        self.assertTrue(text.startswith(f"{ROW_WORD} {number}"))


class StoredTests(LineBase):
    def sell_from_both(self):
        item_a = self.make_sellable(stock="5")
        item_b = self.make_sellable(stock="5", warehouse=self.back)
        invoice = self.sell(
            [
                self.named(item_a, 2, self.warehouse),
                self.named(item_b, 3, self.back),
            ]
        )
        return invoice, item_a, item_b

    def test_two_rows_from_two_warehouses(self):
        invoice, item_a, item_b = self.sell_from_both()
        lines = list(invoice.lines.order_by("position"))
        self.assertIsNone(invoice.warehouse_id)
        self.assertEqual(
            [line.warehouse_id for line in lines],
            [self.warehouse.pk, self.back.pk],
        )
        self.assertEqual(
            [line.warehouse_name for line in lines], ["Own", "Back"]
        )
        self.assertEqual(self.stock_of(item_a), 3)
        self.assertEqual(self.stock_of(item_b, self.back), 2)

    def test_each_movement_is_in_the_warehouse_of_its_row(self):
        invoice, _, _ = self.sell_from_both()
        moves = StockMovement.objects.filter(
            kind="sale_out", reference_id=str(invoice.pk)
        )
        self.assertEqual(moves.count(), 2)
        places = set(moves.values_list("stock_item__warehouse_id", flat=True))
        self.assertEqual(places, {self.warehouse.pk, self.back.pk})

    def test_one_variant_from_two_warehouses(self):
        variant = self.make_sellable(stock="4")
        self.put(variant, self.back, 4)
        invoice = self.sell(
            [
                self.named(variant, 3, self.warehouse),
                self.named(variant, 2, self.back),
            ]
        )
        self.assertEqual(invoice.lines.count(), 2)
        self.assertEqual(self.stock_of(variant), 1)
        self.assertEqual(self.stock_of(variant, self.back), 2)

    def test_name_stays_after_a_rename(self):
        variant = self.make_sellable(stock="5")
        invoice = self.sell([self.named(variant, 1, self.warehouse)])
        Warehouse.objects.filter(pk=self.warehouse.pk).update(name="Renamed")
        line = invoice.lines.get()
        self.assertEqual(line.warehouse_name, "Own")
        self.assertEqual(line.warehouse.name, "Renamed")

    def test_a_chosen_warehouse_is_stored_too(self):
        variant = self.make_sellable(stock=None)
        self.put(variant, self.back, 5)
        invoice = self.sell([self.line(variant)])
        line = invoice.lines.get()
        self.assertEqual(line.warehouse_id, self.back.pk)
        self.assertEqual(line.warehouse_name, "Back")


class NamedShortageTests(LineBase):
    def test_named_row_with_too_little_stock(self):
        variant = self.make_sellable(stock="2")
        self.put(variant, self.back, 9)
        detail = self.rejected([self.named(variant, 3, self.warehouse)])
        self.assert_row_error(detail, 1)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant), 2)
        self.assertEqual(self.stock_of(variant, self.back), 9)

    def test_one_short_named_row_cancels_the_whole_sale(self):
        fine = self.make_sellable(stock="5")
        short = self.make_sellable(stock="1", warehouse=self.back)
        detail = self.rejected(
            [
                self.named(fine, 2, self.warehouse),
                self.named(short, 2, self.back),
            ]
        )
        self.assertEqual(len(detail["lines"]), 1)
        self.assert_row_error(detail, 2)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(fine), 5)

    def test_named_warehouse_without_those_goods(self):
        variant = self.make_sellable(stock=None)
        self.put(variant, self.back, 5)
        detail = self.rejected([self.named(variant, 1, self.warehouse)])
        self.assert_row_error(detail, 1)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant, self.back), 5)