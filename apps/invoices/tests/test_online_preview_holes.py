"""Tests of the gaps that the mutation run mut15 found."""
from apps.catalog.models import StoreProduct
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.online import selectors
from apps.invoices.online.serializers import _NO_LINES
from apps.invoices.tests.test_online_preview import ROW_WORD, PreviewBase
from apps.invoices.tests.test_online_preview_api import ApiBase


class RowPlaceTests(PreviewBase):
    """A price error names the place of its row in the whole cart."""

    def test_price_error_of_the_second_seller(self):
        owner, other, _wh = self.other_seller()
        bare = self.offer(store=other, owner=owner, price=None)
        rows = [self.item_row(), self.item_row(bare, other)]
        self.assert_row(rows, 2)

    def test_price_error_after_a_row_that_cannot_be_sold(self):
        bare = self.offer(price=None)
        off = self.offer()
        StoreProduct.objects.filter(variant=off).update(
            online_enabled=False
        )
        texts = self.failures([self.item_row(off), self.item_row(bare)])
        prefixes = sorted(text.split(":")[0] for text in texts)
        self.assertEqual(prefixes, [f"{ROW_WORD} 1", f"{ROW_WORD} 2"])


class StockChoiceTests(PreviewBase):
    def test_open_warehouse_wins_over_a_bigger_closed_one(self):
        second = self.offer()
        open_wh = make_warehouse(self.store, name="Open")
        closed = make_warehouse(self.store, name="Closed", is_active=False)
        self.put(second, 5, warehouse=open_wh)
        self.put(second, 10, warehouse=closed)
        lines, _totals = self.preview([self.item_row(second, quantity=2)])
        self.assertEqual(lines[0].warehouse_id, open_wh.pk)

    def test_stock_list_is_in_the_documented_order(self):
        second = self.offer()
        late = make_warehouse(self.store, name="Late")
        self.put(second, 3, warehouse=late)
        self.put(second, 4)
        items = selectors.list_seller_stock(
            {self.store.pk}, {self.variant.pk, second.pk}
        )
        keys = [(i.warehouse_id, i.variant_id, i.owner_id) for i in items]
        self.assertEqual(len(keys), 3)
        self.assertEqual(keys, sorted(keys))


class InputHoleTests(ApiBase):
    def test_each_row_field_is_needed(self):
        for key in ("variant_id", "seller_store_id", "quantity"):
            with self.subTest(key=key):
                row = self.item_row()
                del row[key]
                errors = self.refused(self.body([row]))
                self.assertIn("lines", errors)

    def test_blank_postal_code_is_accepted(self):
        self.receiver["postal_code"] = ""
        self.assertEqual(self.post().status_code, 200)

    def test_empty_cart_has_its_own_message(self):
        errors = self.refused(self.body([]))
        self.assertIn(_NO_LINES, str(errors["lines"]))