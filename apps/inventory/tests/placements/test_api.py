from decimal import Decimal

from apps.access.factories import add_member, make_store, make_user
from apps.inventory.models import StockPlacement
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.api_base import (
    UNAUTHENTICATED,
    SellerStockTestBase,
)
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

VIEW = "inventory.stock.view"
FIELDS = {"stock_item_id", "quantity", "placed", "unplaced", "placements"}


def list_url(pk, item_id):
    return f"/api/v1/stores/{pk}/stock/{item_id}/placements/"


def place(item, location, quantity):
    return StockPlacement.objects.create(
        stock_item=item, location=location, quantity=Decimal(quantity)
    )


class PlacementListBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_stock_item(
            self.wh, self.variant, owner=self.store, quantity=Decimal("10")
        )

    def url(self):
        return list_url(self.store.pk, self.item.pk)


class PlacementListPermissionTests(PlacementListBase):
    def test_anonymous_is_rejected(self):
        response = client_for().get(self.url())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        response = client_for(make_user()).get(self.url())
        self.assertEqual(response.status_code, 404)

    def test_other_store_owner_gets_404(self):
        other_owner, _ = make_store()
        response = client_for(other_owner).get(self.url())
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        response = client_for(user).get(self.url())
        self.assertEqual(response.status_code, 403)

    def test_member_with_stock_view_can_read(self):
        user, _ = add_member(self.store, [VIEW])
        response = client_for(user).get(self.url())
        self.assertEqual(response.status_code, 200)

    def test_warehouse_view_alone_is_not_enough(self):
        user, _ = add_member(self.store, ["inventory.warehouse.view"])
        response = client_for(user).get(self.url())
        self.assertEqual(response.status_code, 403)

    def test_permission_is_checked_before_the_item(self):
        user, _ = add_member(self.store, [])
        url = list_url(self.store.pk, 999999)
        self.assertEqual(client_for(user).get(url).status_code, 403)


class PlacementListContentTests(PlacementListBase):
    def test_item_without_placements(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["stock_item_id"], self.item.pk)
        self.assertEqual(response.data["quantity"], "10.000")
        self.assertEqual(response.data["placed"], "0.000")
        self.assertEqual(response.data["unplaced"], "10.000")
        self.assertEqual(response.data["placements"], [])

    def test_rows_and_numbers(self):
        loc = make_location(self.wh, "A-1")
        row = place(self.item, loc, "3")
        response = self.client.get(self.url())
        self.assertEqual(response.data["placed"], "3.000")
        self.assertEqual(response.data["unplaced"], "7.000")
        self.assertEqual(
            response.data["placements"],
            [
                {
                    "id": row.pk,
                    "location": {
                        "id": loc.pk,
                        "code": "A-1",
                        "name": "",
                        "is_active": True,
                    },
                    "quantity": "3.000",
                }
            ],
        )

    def test_rows_are_ordered_by_location(self):
        first = make_location(self.wh, "B-1")
        second = make_location(self.wh, "A-1")
        place(self.item, first, "1")
        place(self.item, second, "2")
        rows = self.client.get(self.url()).data["placements"]
        ids = [row["location"]["id"] for row in rows]
        self.assertEqual(ids, [first.pk, second.pk])
        self.assertEqual(self.client.get(self.url()).data["placed"], "3.000")

    def test_inactive_location_is_still_shown(self):
        loc = make_location(self.wh, "A-1")
        place(self.item, loc, "2")
        loc.is_active = False
        loc.save()
        rows = self.client.get(self.url()).data["placements"]
        self.assertFalse(rows[0]["location"]["is_active"])

    def test_other_items_are_not_mixed_in(self):
        other = make_stock_item(
            self.wh,
            make_stock_variant(),
            owner=self.store,
            quantity=Decimal("5"),
        )
        place(other, make_location(self.wh, "Z-1"), "5")
        place(self.item, make_location(self.wh, "A-1"), "1")
        data = self.client.get(self.url()).data
        self.assertEqual(data["placed"], "1.000")
        self.assertEqual(len(data["placements"]), 1)

    def test_post_is_not_allowed_on_the_list(self):
        response = self.client.post(self.url(), {}, format="json")
        self.assertEqual(response.status_code, 405)


class PlacementListScopeTests(PlacementListBase):
    def test_missing_item_gets_404(self):
        response = self.client.get(list_url(self.store.pk, 999999))
        self.assertEqual(response.status_code, 404)

    def test_item_of_another_store_gets_404(self):
        _, other_store = make_store()
        other_wh = make_warehouse(other_store, "Other")
        item = make_stock_item(
            other_wh,
            self.variant,
            owner=other_store,
            quantity=Decimal("4"),
        )
        response = self.client.get(list_url(self.store.pk, item.pk))
        self.assertEqual(response.status_code, 404)