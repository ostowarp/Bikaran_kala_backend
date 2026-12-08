"""API: taken_from of a transfer that has more than one line."""
from decimal import Decimal

from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.transfers.test_location_api import list_url
from apps.inventory.tests.transfers.test_taken_from_api import TakenBase


class TwoLinesTests(TakenBase):
    def setUp(self):
        super().setUp()
        self.other = make_stock_variant()
        make_store_product(self.store, self.other, self.owner)
        make_stock_item(self.wh, self.other, owner=self.store, quantity=3)

    def create_two(self):
        data = self.body(location_id=self.a.pk)
        data["lines"].append(
            {"variant_id": self.other.pk, "quantity": "3"}
        )
        response = self.client.post(
            list_url(self.store.pk), data, format="json"
        )
        self.assertEqual(response.status_code, 201)
        return {
            Decimal(row["quantity_requested"]): row["taken_from"]
            for row in response.data["lines"]
        }

    def test_each_line_shows_its_own_sources(self):
        taken = self.create_two()
        chosen = taken[Decimal("5")]
        self.assertEqual(
            chosen["locations"],
            [self.source_of(self.a, "5.000")],
        )
        free = taken[Decimal("3")]
        self.assertEqual(Decimal(free["unplaced"]), Decimal("3"))
        self.assertEqual(free["locations"], [])