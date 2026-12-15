"""Automatic warehouse choice of a sale line."""
from apps.inventory.models import StockItem, Warehouse
from apps.inventory.stock.services import adjust_stock
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.tests.sale_create_base import ROW_WORD, SaleCreateBase


class AutoBase(SaleCreateBase):
    """The store has two warehouses: Own and Back."""

    def setUp(self):
        super().setUp()
        self.back = make_warehouse(self.store, name="Back")

    def goods(self, *places):
        """A priced variant; places are (warehouse, amount) pairs."""
        variant = self.make_sellable(stock=None)
        for warehouse, amount in places:
            adjust_stock(
                actor=self.actor,
                store=self.store,
                warehouse=warehouse,
                variant=variant,
                change=amount,
            )
        return variant

    @staticmethod
    def deactivate(warehouse):
        Warehouse.objects.filter(pk=warehouse.pk).update(is_active=False)

    @staticmethod
    def where(invoice):
        """Warehouse ids of the lines, in the order of the lines."""
        lines = invoice.lines.order_by("position")
        return list(lines.values_list("warehouse_id", flat=True))

    def assert_row_error(self, detail, number, index=0):
        """The error at index belongs to the row with this number."""
        text = str(detail["lines"][index])
        self.assertTrue(text.startswith(f"{ROW_WORD} {number}"))


class ChoiceTests(AutoBase):
    def test_the_only_warehouse_with_stock(self):
        variant = self.goods((self.back, 4))
        invoice = self.sell([self.line(variant, 3)])
        self.assertEqual(self.where(invoice), [self.back.pk])
        self.assertEqual(self.stock_of(variant, self.back), 1)
        self.assertEqual(self.stock_of(variant), 0)

    def test_default_warehouse_beats_larger_stock(self):
        main = make_warehouse(self.store, name="Main", is_default=True)
        variant = self.goods((main, 5), (self.back, 9))
        invoice = self.sell([self.line(variant)])
        self.assertEqual(self.where(invoice), [main.pk])

    def test_larger_stock_wins_without_a_default(self):
        variant = self.goods((self.warehouse, 3), (self.back, 9))
        invoice = self.sell([self.line(variant)])
        self.assertEqual(self.where(invoice), [self.back.pk])

    def test_equal_stock_goes_to_the_smaller_id(self):
        variant = self.goods((self.back, 5), (self.warehouse, 5))
        invoice = self.sell([self.line(variant)])
        self.assertEqual(self.where(invoice), [self.warehouse.pk])

    def test_the_warehouse_must_hold_the_whole_quantity(self):
        main = make_warehouse(self.store, name="Main", is_default=True)
        variant = self.goods((main, 2), (self.back, 5))
        invoice = self.sell([self.line(variant, 3)])
        self.assertEqual(self.where(invoice), [self.back.pk])

    def test_inactive_warehouse_is_skipped(self):
        variant = self.goods((self.warehouse, 2), (self.back, 9))
        self.deactivate(self.back)
        invoice = self.sell([self.line(variant)])
        self.assertEqual(self.where(invoice), [self.warehouse.pk])
        self.assertEqual(self.stock_of(variant, self.back), 9)

    def test_three_rows_of_the_example(self):
        item_a = self.goods((self.warehouse, 2), (self.back, 1))
        item_b = self.goods((self.back, 2))
        invoice = self.sell(
            [
                self.line(item_a, 2),
                self.line(item_b, 1),
                self.line(item_a, 1),
            ]
        )
        self.assertEqual(
            self.where(invoice),
            [self.warehouse.pk, self.back.pk, self.back.pk],
        )
        self.assertEqual(self.stock_of(item_a), 0)
        self.assertEqual(self.stock_of(item_a, self.back), 0)
        self.assertEqual(self.stock_of(item_b, self.back), 1)

    def test_named_rows_keep_their_goods_first(self):
        variant = self.goods((self.warehouse, 2), (self.back, 2))
        invoice = self.sell(
            [
                self.line(variant, 2),
                self.line(variant, 2, warehouse_id=self.warehouse.pk),
            ]
        )
        self.assertEqual(
            self.where(invoice), [self.back.pk, self.warehouse.pk]
        )


class ShortageTests(AutoBase):
    def test_stock_only_in_an_inactive_warehouse(self):
        variant = self.goods((self.back, 5))
        self.deactivate(self.back)
        detail = self.rejected([self.line(variant)])
        self.assert_row_error(detail, 1)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant, self.back), 5)

    def test_one_row_is_never_split_between_warehouses(self):
        variant = self.goods((self.warehouse, 2), (self.back, 2))
        detail = self.rejected([self.line(variant, 3)])
        self.assert_row_error(detail, 1)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant), 2)
        self.assertEqual(self.stock_of(variant, self.back), 2)

    def test_the_error_names_its_row(self):
        fine = self.goods((self.warehouse, 5))
        short = self.goods((self.warehouse, 1))
        detail = self.rejected([self.line(fine), self.line(short, 2)])
        self.assertEqual(len(detail["lines"]), 1)
        self.assert_row_error(detail, 2)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(fine), 5)

    def test_every_short_row_is_reported(self):
        first = self.goods((self.warehouse, 1))
        second = self.goods((self.back, 1))
        detail = self.rejected(
            [self.line(first, 2), self.line(second, 2)]
        )
        self.assertEqual(len(detail["lines"]), 2)
        self.assert_row_error(detail, 1, index=0)
        self.assert_row_error(detail, 2, index=1)
        self.assert_nothing_sold()

    def test_rows_of_one_variant_share_the_stock(self):
        variant = self.goods((self.warehouse, 3))
        detail = self.rejected(
            [self.line(variant, 2), self.line(variant, 2)]
        )
        self.assertEqual(len(detail["lines"]), 1)
        self.assert_row_error(detail, 2)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant), 3)

    def test_a_bad_quantity_is_left_to_the_invoice(self):
        variant = self.goods((self.warehouse, 5))
        self.rejected([self.line(variant, -1)])
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant), 5)

    def test_a_bad_quantity_on_a_named_row(self):
        variant = self.goods((self.warehouse, 5))
        self.rejected(
            [self.line(variant, -1, warehouse_id=self.warehouse.pk)]
        )
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(variant), 5)


class OtherPlacesTests(AutoBase):
    """Stock outside the warehouses of the store is never chosen."""

    def central_stock(self, variant, amount):
        central = make_warehouse(None, name="Central")
        StockItem.objects.create(
            warehouse=central,
            variant=variant,
            owner=self.store,
            quantity=amount,
        )
        return central

    def test_central_stock_of_the_store_is_not_chosen(self):
        variant = self.goods((self.warehouse, 3))
        self.central_stock(variant, 9)
        invoice = self.sell([self.line(variant, 2)])
        self.assertEqual(self.where(invoice), [self.warehouse.pk])
        self.assertEqual(self.stock_of(variant), 1)

    def test_only_central_stock_is_a_shortage(self):
        variant = self.goods()
        central = self.central_stock(variant, 9)
        detail = self.rejected([self.line(variant, 2)])
        self.assert_row_error(detail, 1)
        self.assert_nothing_sold()
        item = StockItem.objects.get(warehouse=central, variant=variant)
        self.assertEqual(item.quantity, 9)

    def test_platform_stock_in_a_store_warehouse_is_ignored(self):
        variant = self.goods((self.warehouse, 3))
        StockItem.objects.create(
            warehouse=self.back,
            variant=variant,
            owner=None,
            quantity=9,
        )
        invoice = self.sell([self.line(variant, 2)])
        self.assertEqual(self.where(invoice), [self.warehouse.pk])
        self.assertEqual(self.stock_of(variant), 1)
