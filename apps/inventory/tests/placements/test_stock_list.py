from decimal import Decimal

from apps.access.factories import add_member, make_store
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.placements.test_api import place
from apps.inventory.tests.stock.api_base import SellerStockTestBase, details
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

VIEW = "inventory.stock.view"


def stock_url(pk):
    return f"/api/v1/stores/{pk}/stock/"


class StockListBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_stock_item(
            self.wh, self.variant, owner=self.store, quantity=Decimal("10")
        )
        self.a = make_location(self.wh, "A-1")
        self.b = make_location(self.wh, "B-1")

    def get(self, query="", client=None):
        url = stock_url(self.store.pk) + query
        return (client or self.client).get(url)

    def rows(self, query=""):
        response = self.get(query)
        self.assertEqual(response.status_code, 200)
        return {row["id"]: row for row in response.data["results"]}

    def numbers(self, row):
        return Decimal(str(row["placed"])), Decimal(str(row["unplaced"]))

    def new_item(self, warehouse=None, quantity="5"):
        return make_stock_item(
            warehouse or self.wh,
            make_stock_variant(),
            owner=self.store,
            quantity=Decimal(quantity),
        )


class PlacedNumbersTests(StockListBase):
    def test_row_without_placements(self):
        row = self.rows()[self.item.pk]
        self.assertEqual(self.numbers(row), (Decimal("0"), Decimal("10")))

    def test_partly_placed_row(self):
        place(self.item, self.a, "3")
        place(self.item, self.b, "4")
        row = self.rows()[self.item.pk]
        self.assertEqual(self.numbers(row), (Decimal("7"), Decimal("3")))

    def test_fully_placed_row(self):
        place(self.item, self.a, "10")
        row = self.rows()[self.item.pk]
        self.assertEqual(self.numbers(row), (Decimal("10"), Decimal("0")))

    def test_numbers_have_three_decimals(self):
        place(self.item, self.a, "3")
        row = self.rows()[self.item.pk]
        self.assertEqual(row["placed"], "3.000")
        self.assertEqual(row["unplaced"], "7.000")

    def test_other_rows_do_not_count(self):
        other = self.new_item()
        place(other, self.a, "2")
        rows = self.rows()
        self.assertEqual(self.numbers(rows[self.item.pk])[0], Decimal("0"))
        self.assertEqual(self.numbers(rows[other.pk])[0], Decimal("2"))

    def test_central_row_has_no_placements(self):
        central = make_warehouse(None, "Central")
        row_item = make_stock_item(
            central, self.variant, owner=self.store, quantity=Decimal("5")
        )
        row = self.rows()[row_item.pk]
        self.assertEqual(self.numbers(row), (Decimal("0"), Decimal("5")))

    def test_row_with_many_placements_appears_once(self):
        place(self.item, self.a, "3")
        place(self.item, self.b, "4")
        results = self.get().data["results"]
        self.assertEqual([row["id"] for row in results], [self.item.pk])


class LocationFilterTests(StockListBase):
    def ids(self, query):
        return set(self.rows(query))

    def test_keeps_only_rows_with_units_there(self):
        other = self.new_item()
        self.new_item()
        place(self.item, self.a, "3")
        place(other, self.b, "2")
        self.assertEqual(self.ids("?location_code=A-1"), {self.item.pk})

    def test_row_keeps_its_whole_totals(self):
        place(self.item, self.a, "3")
        place(self.item, self.b, "4")
        row = self.rows("?location_code=A-1")[self.item.pk]
        self.assertEqual(self.numbers(row), (Decimal("7"), Decimal("3")))

    def test_code_ignores_case_and_leading_zeros(self):
        place(self.item, self.a, "3")
        ids = self.ids("?location_code=a-01")
        self.assertEqual(ids, {self.item.pk})

    def test_unknown_code_gives_an_empty_list(self):
        place(self.item, self.a, "3")
        self.assertEqual(self.ids("?location_code=Z-9"), set())

    def test_blank_code_is_rejected(self):
        response = self.get("?location_code=")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))

    def test_invalid_code_is_rejected(self):
        response = self.get("?location_code=" + "A" * 33)
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))

    def test_inactive_location_still_matches(self):
        self.a.is_active = False
        self.a.save()
        place(self.item, self.a, "3")
        self.assertEqual(self.ids("?location_code=A-1"), {self.item.pk})

    def test_location_in_another_warehouse(self):
        second = make_warehouse(self.store, "Second")
        spot = make_location(second, "Z-1")
        other = self.new_item(second)
        place(other, spot, "2")
        self.assertEqual(self.ids("?location_code=Z-1"), {other.pk})
        query = f"?location_code=Z-1&warehouse_id={self.wh.pk}"
        self.assertEqual(self.ids(query), set())

    def test_same_code_of_another_store_does_not_leak(self):
        _, other_store = make_store()
        other_wh = make_warehouse(other_store, "Other")
        spot = make_location(other_wh, "A-1")
        theirs = make_stock_item(
            other_wh,
            make_stock_variant(),
            owner=other_store,
            quantity=Decimal("5"),
        )
        place(theirs, spot, "2")
        place(self.item, self.a, "1")
        self.assertEqual(self.ids("?location_code=A-1"), {self.item.pk})


class StockListPermissionTests(StockListBase):
    def test_viewer_sees_the_numbers(self):
        user, _ = add_member(self.store, [VIEW])
        place(self.item, self.a, "3")
        response = self.get("", client_for(user))
        self.assertEqual(response.status_code, 200)
        row = response.data["results"][0]
        self.assertEqual(row["placed"], "3.000")