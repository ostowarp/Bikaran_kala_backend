"""Applying a stocktake takes missing units out of the places."""
from decimal import Decimal

from apps.inventory.models import StockItem, StockPlacement
from apps.inventory.placements.services import place_stock
from apps.inventory.stock import services as stock_services
from apps.inventory.stocktakes import services
from apps.inventory.tests.locations.base import make_location

from .flow_base import StocktakeFlowBase

START = {"A-1": Decimal("7"), "B-1": Decimal("2")}


class PlacesApplyTests(StocktakeFlowBase):
    """Stock 10 in "Mine": A-1 has 7, B-1 has 2 and 1 is unplaced."""

    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)
        self.item = StockItem.objects.get(
            warehouse=self.wh, variant=self.variant, owner=self.store
        )
        self.a = make_location(self.wh, "A-1")
        self.b = make_location(self.wh, "B-1")
        self.put(self.a, "7")
        self.put(self.b, "2")

    def put(self, location, quantity):
        place_stock(
            actor=self.owner, store=self.store, stock_item=self.item,
            location=location, quantity=quantity,
        )

    def placed(self):
        rows = StockPlacement.objects.filter(stock_item=self.item)
        return {
            row.location.code: row.quantity
            for row in rows.select_related("location")
        }

    def quantity(self):
        return StockItem.objects.get(pk=self.item.pk).quantity

    def source(self, location, quantity):
        return {
            "location_id": location.pk, "code": location.code,
            "quantity": quantity,
        }

    def apply(self, counted):
        take = self.start("full")
        entry = (self.line(take), counted)
        if Decimal(counted) != Decimal("10"):
            entry += ("recount",)
        self.count(take, entry)
        services.submit_stocktake(actor=self.owner, stocktake=take)
        services.apply_stocktake(actor=self.owner, stocktake=take)
        return take

    def test_missing_units_come_out_of_places(self):
        take = self.apply("6")
        [move] = self.moves(take)
        self.assertEqual(self.quantity(), Decimal("6"))
        self.assertEqual(self.placed(), {"A-1": Decimal("6")})
        self.assertEqual(move.kind, stock_services.KIND_COUNT_OUT)
        self.assertEqual(move.placement_sources, {
            "unplaced": "1.000",
            "locations": [
                self.source(self.b, "2.000"),
                self.source(self.a, "1.000"),
            ],
        })

    def test_count_of_zero_empties_the_places(self):
        take = self.apply("0")
        [move] = self.moves(take)
        self.assertEqual(self.quantity(), Decimal("0"))
        self.assertEqual(self.placed(), {})
        self.assertEqual(move.placement_sources, {
            "unplaced": "1.000",
            "locations": [
                self.source(self.b, "2.000"),
                self.source(self.a, "7.000"),
            ],
        })

    def test_more_units_stay_unplaced(self):
        take = self.apply("13")
        [move] = self.moves(take)
        self.assertEqual(self.quantity(), Decimal("13"))
        self.assertEqual(self.placed(), START)
        self.assertEqual(move.kind, stock_services.KIND_COUNT_IN)
        self.assertEqual(move.placement_sources, {})

    def test_matching_count_changes_nothing(self):
        take = self.apply("10")
        self.assertEqual(self.moves(take), [])
        self.assertEqual(self.quantity(), Decimal("10"))
        self.assertEqual(self.placed(), START)