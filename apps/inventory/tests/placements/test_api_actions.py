from decimal import Decimal

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import make_unit
from apps.core.models import AuditLog
from apps.inventory.models import StockPlacement
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.placements.test_api import list_url, place
from apps.inventory.tests.stock.api_base import (
    UNAUTHENTICATED,
    SellerStockTestBase,
    details,
)
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

ADJUST = "inventory.stock.adjust"
VIEW = "inventory.stock.view"
ACTIONS = ("place", "move", "remove")
FIELDS = {"stock_item_id", "quantity", "placed", "unplaced", "placements"}


def action_url(pk, item_id, action):
    return f"{list_url(pk, item_id)}{action}/"


class ActionBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_stock_item(
            self.wh, self.variant, owner=self.store, quantity=Decimal("10")
        )
        self.a = make_location(self.wh, "A-1")
        self.b = make_location(self.wh, "B-1")

    def url(self, action, item_id=None):
        return action_url(self.store.pk, item_id or self.item.pk, action)

    def send(self, action, data, client=None, item_id=None):
        client = client or self.client
        return client.post(self.url(action, item_id), data, format="json")

    def qty(self, location):
        row = StockPlacement.objects.filter(
            stock_item=self.item, location=location
        ).first()
        return row.quantity if row else Decimal("0")

    def bodies(self):
        return {
            "place": {"location": self.a.pk, "quantity": "1"},
            "move": {
                "source": self.a.pk,
                "target": self.b.pk,
                "quantity": "1",
            },
            "remove": {"location": self.a.pk, "quantity": "1"},
        }


class ActionPermissionTests(ActionBase):
    def test_anonymous_is_rejected(self):
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                response = self.send(action, body, client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                client = client_for(make_user())
                self.assertEqual(
                    self.send(action, body, client).status_code, 404
                )

    def test_other_store_owner_gets_404(self):
        other_owner, _ = make_store()
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                client = client_for(other_owner)
                self.assertEqual(
                    self.send(action, body, client).status_code, 404
                )

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                response = self.send(action, body, client_for(user))
                self.assertEqual(response.status_code, 403)

    def test_stock_view_alone_cannot_write(self):
        user, _ = add_member(self.store, [VIEW])
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                response = self.send(action, body, client_for(user))
                self.assertEqual(response.status_code, 403)

    def test_stock_adjust_can_place(self):
        user, _ = add_member(self.store, [ADJUST])
        body = self.bodies()["place"]
        response = self.send("place", body, client_for(user))
        self.assertEqual(response.status_code, 200)

    def test_permission_is_checked_before_the_item(self):
        user, _ = add_member(self.store, [])
        response = self.send("place", {}, client_for(user), item_id=999999)
        self.assertEqual(response.status_code, 403)


class ActionScopeTests(ActionBase):
    def test_missing_item_gets_404(self):
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                response = self.send(action, body, item_id=999999)
                self.assertEqual(response.status_code, 404)

    def test_item_of_another_store_gets_404(self):
        _, other_store = make_store()
        item = make_stock_item(
            make_warehouse(other_store, "Other"),
            self.variant,
            owner=other_store,
            quantity=Decimal("4"),
        )
        for action, body in self.bodies().items():
            with self.subTest(action=action):
                response = self.send(action, body, item_id=item.pk)
                self.assertEqual(response.status_code, 404)

    def test_item_is_checked_before_the_body(self):
        response = self.send("place", {}, item_id=999999)
        self.assertEqual(response.status_code, 404)

    def test_wrong_methods_are_not_allowed(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                url = self.url(action)
                self.assertEqual(self.client.get(url).status_code, 405)
                response = self.client.patch(url, {}, format="json")
                self.assertEqual(response.status_code, 405)
                self.assertEqual(self.client.delete(url).status_code, 405)

    def test_multipart_gets_415(self):
        response = self.client.post(
            self.url("place"),
            {"location": self.a.pk, "quantity": "1"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)

    def test_central_row_lists_empty(self):
        central = make_warehouse(None, "Central")
        item = make_stock_item(
            central, self.variant, owner=self.store, quantity=Decimal("5")
        )
        response = self.client.get(list_url(self.store.pk, item.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["placed"], "0.000")
        self.assertEqual(response.data["placements"], [])

    def test_central_row_cannot_be_placed(self):
        central = make_warehouse(None, "Central")
        item = make_stock_item(
            central, self.variant, owner=self.store, quantity=Decimal("5")
        )
        body = {"location": self.a.pk, "quantity": "1"}
        response = self.send("place", body, item_id=item.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(StockPlacement.objects.count(), 0)


class PlaceTests(ActionBase):
    def test_place_returns_the_summary(self):
        body = {"location": self.a.pk, "quantity": "3"}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["stock_item_id"], self.item.pk)
        self.assertEqual(response.data["quantity"], "10.000")
        self.assertEqual(response.data["placed"], "3.000")
        self.assertEqual(response.data["unplaced"], "7.000")
        rows = response.data["placements"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["location"]["id"], self.a.pk)
        self.assertEqual(rows[0]["quantity"], "3.000")
        self.assertEqual(self.qty(self.a), Decimal("3"))

    def test_place_twice_adds_up(self):
        self.send("place", {"location": self.a.pk, "quantity": "3"})
        response = self.send("place", {"location": self.a.pk, "quantity": "2"})
        self.assertEqual(response.data["placed"], "5.000")
        self.assertEqual(len(response.data["placements"]), 1)

    def test_json_number_quantity_is_accepted(self):
        response = self.send("place", {"location": self.a.pk, "quantity": 3})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["placed"], "3.000")

    def test_more_than_the_stock_is_rejected(self):
        body = {"location": self.a.pk, "quantity": "11"}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", details(response))
        self.assertEqual(StockPlacement.objects.count(), 0)

    def test_inactive_location_is_rejected(self):
        self.a.is_active = False
        self.a.save()
        response = self.send("place", {"location": self.a.pk, "quantity": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))

    def test_location_of_another_store_is_not_found(self):
        _, other = make_store()
        foreign = make_location(make_warehouse(other, "Other"), "Z-1")
        body = {"location": foreign.pk, "quantity": "1"}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))
        self.assertIn("محل پیدا نشد.", str(details(response)))

    def test_missing_location_is_not_found(self):
        response = self.send("place", {"location": 999999, "quantity": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("محل پیدا نشد.", str(details(response)))

    def test_location_of_another_warehouse_is_rejected(self):
        second = make_warehouse(self.store, "Second")
        elsewhere = make_location(second, "C-1")
        body = {"location": elsewhere.pk, "quantity": "1"}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))

    def test_missing_fields(self):
        response = self.send("place", {})
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))
        self.assertIn("quantity", details(response))

    def test_unknown_field_is_rejected(self):
        body = {"location": self.a.pk, "quantity": "1", "extra": 1}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("extra", details(response))

    def test_bad_quantities(self):
        for value in ("0", "-1", "abc", "", None, True):
            with self.subTest(value=value):
                body = {"location": self.a.pk, "quantity": value}
                response = self.send("place", body)
                self.assertEqual(response.status_code, 400)
                self.assertIn("quantity", details(response))
        self.assertEqual(StockPlacement.objects.count(), 0)

    def test_whole_unit_rejects_fractions(self):
        body = {"location": self.a.pk, "quantity": "1.5"}
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", details(response))

    def test_decimal_unit_accepts_fractions(self):
        variant = make_stock_variant(unit=make_unit(allows_decimal=True))
        item = make_stock_item(
            self.wh, variant, owner=self.store, quantity=Decimal("10")
        )
        body = {"location": self.a.pk, "quantity": "2.5"}
        response = self.send("place", body, item_id=item.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["placed"], "2.500")

    def test_place_writes_an_audit_log(self):
        self.send("place", {"location": self.a.pk, "quantity": "1"})
        logs = AuditLog.objects.filter(action="stock_placement.placed")
        self.assertEqual(logs.count(), 1)


class MoveTests(ActionBase):
    def move(self, source, target, quantity="2"):
        body = {
            "source": source.pk,
            "target": target.pk,
            "quantity": quantity,
        }
        return self.send("move", body)

    def test_move_returns_the_summary(self):
        place(self.item, self.a, "5")
        response = self.move(self.a, self.b)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["placed"], "5.000")
        self.assertEqual(response.data["unplaced"], "5.000")
        self.assertEqual(len(response.data["placements"]), 2)
        self.assertEqual(self.qty(self.a), Decimal("3"))
        self.assertEqual(self.qty(self.b), Decimal("2"))

    def test_same_source_and_target_is_rejected(self):
        place(self.item, self.a, "5")
        response = self.move(self.a, self.a)
        self.assertEqual(response.status_code, 400)
        self.assertIn("target", details(response))

    def test_inactive_target_is_rejected(self):
        place(self.item, self.a, "5")
        self.b.is_active = False
        self.b.save()
        response = self.move(self.a, self.b)
        self.assertEqual(response.status_code, 400)
        self.assertIn("target", details(response))

    def test_inactive_source_is_allowed(self):
        place(self.item, self.a, "5")
        self.a.is_active = False
        self.a.save()
        self.assertEqual(self.move(self.a, self.b).status_code, 200)

    def test_not_enough_in_the_source_is_rejected(self):
        place(self.item, self.a, "1")
        response = self.move(self.a, self.b, "2")
        self.assertEqual(response.status_code, 400)
        self.assertTrue(set(details(response)) & {"source", "quantity"})
        self.assertEqual(self.qty(self.a), Decimal("1"))

    def test_target_of_another_store_is_not_found(self):
        place(self.item, self.a, "5")
        _, other = make_store()
        foreign = make_location(make_warehouse(other, "Other"), "Z-1")
        response = self.move(self.a, foreign)
        self.assertEqual(response.status_code, 400)
        self.assertIn("target", details(response))
        self.assertIn("محل پیدا نشد.", str(details(response)))

    def test_missing_fields(self):
        response = self.send("move", {})
        self.assertEqual(response.status_code, 400)
        for key in ("source", "target", "quantity"):
            self.assertIn(key, details(response))

    def test_unknown_field_is_rejected(self):
        body = {
            "source": self.a.pk,
            "target": self.b.pk,
            "quantity": "1",
            "extra": 1,
        }
        response = self.send("move", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("extra", details(response))


class RemoveTests(ActionBase):
    def remove(self, location, quantity="1"):
        body = {"location": location.pk, "quantity": quantity}
        return self.send("remove", body)

    def test_partial_remove(self):
        place(self.item, self.a, "3")
        response = self.remove(self.a, "1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["placed"], "2.000")
        self.assertEqual(response.data["unplaced"], "8.000")
        self.assertEqual(self.qty(self.a), Decimal("2"))

    def test_full_remove_deletes_the_row(self):
        place(self.item, self.a, "3")
        response = self.remove(self.a, "3")
        self.assertEqual(response.data["placements"], [])
        self.assertEqual(response.data["placed"], "0.000")
        self.assertEqual(StockPlacement.objects.count(), 0)

    def test_more_than_placed_is_rejected(self):
        place(self.item, self.a, "3")
        response = self.remove(self.a, "4")
        self.assertEqual(response.status_code, 400)
        self.assertTrue(set(details(response)) & {"location", "quantity"})
        self.assertEqual(self.qty(self.a), Decimal("3"))

    def test_empty_location_is_rejected(self):
        response = self.remove(self.a)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(set(details(response)) & {"location", "quantity"})

    def test_inactive_location_is_allowed(self):
        place(self.item, self.a, "3")
        self.a.is_active = False
        self.a.save()
        self.assertEqual(self.remove(self.a).status_code, 200)

    def test_missing_fields(self):
        response = self.send("remove", {})
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))
        self.assertIn("quantity", details(response))

    def test_unknown_field_is_rejected(self):
        body = {"location": self.a.pk, "quantity": "1", "extra": 1}
        response = self.send("remove", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("extra", details(response))