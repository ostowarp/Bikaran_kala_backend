from decimal import Decimal

from apps.inventory.models import StockPlacement
from apps.inventory.stock import services
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import make_stock_item


class MovementSourcesApiTests(SellerStockTestBase):
    """Stock of 10: A-1 holds 7, B-1 holds 2 and 1 has no place."""

    def setUp(self):
        super().setUp()
        self.item = make_stock_item(self.wh, self.variant, self.store, 10)
        self.a = make_location(self.wh, "A-1")
        self.b = make_location(self.wh, "B-1")
        for location, quantity in ((self.a, 7), (self.b, 2)):
            StockPlacement.objects.create(
                stock_item=self.item, location=location, quantity=quantity
            )

    def take(self, change, from_locations):
        return services.apply_movement(
            actor=self.owner, warehouse=self.wh, variant=self.variant,
            owner=self.store, kind=services.KIND_TRANSFER_OUT,
            change=Decimal(change), from_locations=from_locations,
        )

    def row(self, movement):
        url = f"/api/v1/stores/{self.store.pk}/stock-movements/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        rows = {r["id"]: r for r in response.data["results"]}
        return rows[movement.pk]

    def test_row_shows_where_it_came_from(self):
        row = self.row(self.take(-5, True))
        self.assertEqual(
            row["placement_sources"],
            {
                "unplaced": "1.000",
                "locations": [
                    {
                        "location_id": self.b.pk,
                        "code": "B-1",
                        "quantity": "2.000",
                    },
                    {
                        "location_id": self.a.pk,
                        "code": "A-1",
                        "quantity": "2.000",
                    },
                ],
            },
        )

    def test_plain_decrease_shows_empty_sources(self):
        row = self.row(self.take(-1, False))
        self.assertEqual(row["placement_sources"], {})