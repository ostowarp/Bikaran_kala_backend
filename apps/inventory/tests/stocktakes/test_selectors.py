from apps.access.factories import make_store
from apps.inventory.stocktakes import selectors, services
from apps.inventory.tests.stock.base import make_stock_item
from apps.inventory.tests.warehouses.base import make_warehouse

from .flow_base import StocktakeFlowBase


class SelectorBase(StocktakeFlowBase):
    """Three full stocktakes: ours, another store's, and the central warehouse's."""

    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)
        self.variant2 = self.extra_variant()
        self.stock(self.wh, 4, variant=self.variant2)
        self.take = self.start("full")
        self.line1 = self.line(self.take)
        self.line2 = self.line(self.take, self.variant2)
        _owner, self.store2 = make_store()
        self.wh2 = make_warehouse(self.store2, "Theirs")
        make_stock_item(self.wh2, self.variant, owner=self.store2, quantity=3)
        self.their_take = self.start("full", warehouse=self.wh2)
        self.platform_stock(self.central, 5)
        self.central_take = self.start("full", warehouse=self.central)

    def ids(self, rows):
        return {row.pk for row in rows}

    def cancel(self):
        return services.cancel_stocktake(actor=self.owner, stocktake=self.take)


class ListStocktakesTests(SelectorBase):
    def test_store_list_has_only_its_own(self):
        rows = selectors.list_store_stocktakes(self.store)
        self.assertEqual(self.ids(rows), {self.take.pk})

    def test_store_list_of_another_store(self):
        rows = selectors.list_store_stocktakes(self.store2)
        self.assertEqual(self.ids(rows), {self.their_take.pk})

    def test_store_list_filters(self):
        self.cancel()
        again = self.start("full")
        listed = selectors.list_store_stocktakes
        self.assertEqual(
            self.ids(listed(self.store, status="cancelled")), {self.take.pk}
        )
        self.assertEqual(
            self.ids(listed(self.store, status="counting")), {again.pk}
        )
        self.assertEqual(
            self.ids(listed(self.store, kind="full")), {self.take.pk, again.pk}
        )
        self.assertEqual(self.ids(listed(self.store, kind="partial")), set())
        self.assertEqual(
            self.ids(listed(self.store, warehouse_id=self.wh.pk)),
            {self.take.pk, again.pk},
        )
        self.assertEqual(
            self.ids(listed(self.store, warehouse_id=self.wh2.pk)), set()
        )

    def test_all_list_has_everything(self):
        rows = selectors.list_all_stocktakes()
        self.assertEqual(
            self.ids(rows),
            {self.take.pk, self.their_take.pk, self.central_take.pk},
        )

    def test_all_list_narrowed_to_a_store(self):
        rows = selectors.list_all_stocktakes(store=self.store2)
        self.assertEqual(self.ids(rows), {self.their_take.pk})

    def test_all_list_narrowed_to_the_platform(self):
        rows = selectors.list_all_stocktakes(platform=True)
        self.assertEqual(self.ids(rows), {self.central_take.pk})

    def test_all_list_store_and_platform_together_is_an_error(self):
        with self.assertRaises(ValueError):
            selectors.list_all_stocktakes(store=self.store, platform=True)

    def test_all_list_warehouse_filter(self):
        rows = selectors.list_all_stocktakes(warehouse_id=self.wh2.pk)
        self.assertEqual(self.ids(rows), {self.their_take.pk})


class GetStocktakeTests(SelectorBase):
    def test_store_get_returns_its_own(self):
        found = selectors.get_store_stocktake(self.store, self.take.pk)
        self.assertEqual(found.pk, self.take.pk)

    def test_store_get_hides_another_stores_stocktake(self):
        self.assertIsNone(
            selectors.get_store_stocktake(self.store, self.their_take.pk)
        )

    def test_store_get_of_a_missing_id_is_none(self):
        self.assertIsNone(selectors.get_store_stocktake(self.store, 999999999))

    def test_get_returns_any_stocktake(self):
        found = selectors.get_stocktake(self.central_take.pk)
        self.assertEqual(found.pk, self.central_take.pk)

    def test_get_of_a_missing_id_is_none(self):
        self.assertIsNone(selectors.get_stocktake(999999999))

    def test_open_stocktake_is_found(self):
        self.assertEqual(selectors.get_open_stocktake(self.wh).pk, self.take.pk)
        self.assertEqual(
            selectors.get_open_stocktake(self.central).pk, self.central_take.pk
        )

    def test_no_open_stocktake_after_cancel(self):
        self.cancel()
        self.assertIsNone(selectors.get_open_stocktake(self.wh))


class ListLinesTests(SelectorBase):
    def lines(self, **kwargs):
        return selectors.list_stocktake_lines(self.take, **kwargs)

    def test_all_lines(self):
        self.assertEqual(
            self.ids(self.lines()), {self.line1.pk, self.line2.pk}
        )

    def test_only_uncounted(self):
        self.count(self.take, (self.line1, "10"))
        self.assertEqual(
            self.ids(self.lines(only_uncounted=True)), {self.line2.pk}
        )

    def test_only_discrepancy(self):
        self.count(self.take, (self.line1, "10"), (self.line2, "3"))
        self.assertEqual(
            self.ids(self.lines(only_discrepancy=True)), {self.line2.pk}
        )

    def test_uncounted_line_is_not_a_discrepancy(self):
        self.count(self.take, (self.line1, "10"))
        self.assertEqual(self.ids(self.lines(only_discrepancy=True)), set())

    def test_zero_count_is_a_discrepancy(self):
        self.count(self.take, (self.line1, "0"), (self.line2, "4"))
        self.assertEqual(
            self.ids(self.lines(only_discrepancy=True)), {self.line1.pk}
        )

    def test_lines_load_in_one_query(self):
        with self.assertNumQueries(1):
            rows = list(self.lines())
            for row in rows:
                row.variant.product.unit
                row.owner