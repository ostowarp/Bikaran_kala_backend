"""Transfers out of a seller warehouse and where the goods come from."""
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.inventory.models import (
    StockItem, StockMovement, StockPlacement, StockTransfer,
    WarehouseLocation,
)
from apps.inventory.placements.services import place_stock
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import make_stock_item, make_stock_variant
from apps.inventory.tests.transfers.base import STATUS
from apps.inventory.tests.transfers.test_instant_services import (
    assert_nothing_written, movements_of,
)
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import rules, services

SELLER_INTERNAL = "seller_internal"
PLATFORM_INTERNAL = "platform_internal"
S2P = "seller_to_platform"
R2S = "return_to_seller"

START = {"A-1": Decimal("7"), "B-1": Decimal("2")}


class LocationBase(SellerStockTestBase):
    """Stock 10 in "Mine": A-1 has 7, B-1 has 2 and 1 is unplaced."""

    def setUp(self):
        super().setUp()
        self.wh2 = make_warehouse(self.store, "Second")
        make_stock_item(self.wh, self.variant, owner=self.store, quantity=10)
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

    def stock(self):
        return StockItem.objects.get(pk=self.item.pk).quantity

    def pick(self, location):
        return {self.variant.pk: location.pk}

    def source_of(self, location, quantity):
        return {
            "location_id": location.pk, "code": location.code,
            "quantity": quantity,
        }

    def assert_lines_error(self, call):
        with self.assertRaises(ValidationError) as ctx:
            call()
        self.assertIn("lines", ctx.exception.detail)
        return str(ctx.exception.detail["lines"][0])


class InstantLocationTests(LocationBase):
    def transfer(self, quantity="5", **extra):
        args = {
            "actor": self.owner, "kind": SELLER_INTERNAL,
            "from_warehouse": self.wh, "to_warehouse": self.wh2,
            "owner": self.store,
            "lines": [{"variant": self.variant, "quantity": quantity}],
        }
        args.update(extra)
        return services.create_instant_transfer(**args)

    def assert_untouched(self):
        self.assertEqual(self.stock(), Decimal("10"))
        self.assertEqual(self.placed(), START)
        assert_nothing_written(self)
        self.assertFalse(StockItem.objects.filter(warehouse=self.wh2).exists())

    def test_without_location_takes_unplaced_then_smallest(self):
        transfer = self.transfer()
        out, into = movements_of(transfer)
        self.assertEqual(self.placed(), {"A-1": Decimal("5")})
        self.assertEqual(self.stock(), Decimal("5"))
        self.assertEqual(out.placement_sources, {
            "unplaced": "1.000",
            "locations": [
                self.source_of(self.b, "2.000"),
                self.source_of(self.a, "2.000"),
            ],
        })
        self.assertEqual(into.placement_sources, {})
        others = StockPlacement.objects.exclude(stock_item=self.item)
        self.assertFalse(others.exists())

    def test_with_location_takes_only_there(self):
        transfer = self.transfer(locations=self.pick(self.a))
        out, _into = movements_of(transfer)
        self.assertEqual(
            self.placed(), {"A-1": Decimal("2"), "B-1": Decimal("2")}
        )
        self.assertEqual(out.placement_sources, {
            "unplaced": "0.000",
            "locations": [self.source_of(self.a, "5.000")],
        })

    def test_small_amount_comes_from_unplaced_only(self):
        transfer = self.transfer(quantity="1")
        out, _into = movements_of(transfer)
        self.assertEqual(self.placed(), START)
        self.assertEqual(
            out.placement_sources, {"unplaced": "1.000", "locations": []}
        )

    def test_short_place_rejected_under_lines(self):
        message = self.assert_lines_error(
            lambda: self.transfer(locations=self.pick(self.b))
        )
        self.assertIn(str(self.variant.pk), message)
        self.assert_untouched()

    def test_place_of_other_warehouse_rejected(self):
        other = make_location(self.wh2, "A-1")
        self.assert_lines_error(
            lambda: self.transfer(locations=self.pick(other))
        )
        self.assert_untouched()

    def test_variant_not_in_lines_rejected(self):
        other = make_stock_variant()
        self.assert_lines_error(
            lambda: self.transfer(locations={other.pk: self.a.pk})
        )
        self.assert_untouched()

    def test_inactive_place_can_be_taken_from(self):
        WarehouseLocation.objects.filter(pk=self.a.pk).update(is_active=False)
        self.transfer(locations=self.pick(self.a))
        self.assertEqual(
            self.placed(), {"A-1": Decimal("2"), "B-1": Decimal("2")}
        )

    def test_total_shortage_stays_under_change(self):
        with self.assertRaises(ValidationError) as ctx:
            self.transfer(quantity="11", locations=self.pick(self.a))
        self.assertIn("change", ctx.exception.detail)
        self.assert_untouched()

    def test_central_source_rejects_locations(self):
        first = make_warehouse(name="Central 1")
        second = make_warehouse(name="Central 2")
        self.assert_lines_error(
            lambda: services.create_instant_transfer(
                actor=self.owner, kind=PLATFORM_INTERNAL,
                from_warehouse=first, to_warehouse=second, owner=None,
                lines=[{"variant": self.variant, "quantity": "1"}],
                locations=self.pick(self.a),
            )
        )
        self.assertFalse(StockTransfer.objects.exists())


class ShipLocationTests(LocationBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user()
        self.central = make_warehouse(name="Central")

    def approved(self, quantity="5"):
        transfer = services.request_transfer(
            actor=self.owner, kind=S2P,
            from_warehouse=self.wh, to_warehouse=self.central,
            owner=self.store,
            lines=[{"variant": self.variant, "quantity": quantity}],
        )
        services.approve_transfer(actor=self.admin, transfer=transfer)
        return transfer

    def ship(self, transfer, **extra):
        return services.ship_transfer(
            actor=self.owner, transfer=transfer, side=rules.SELLER, **extra,
        )

    def assert_not_shipped(self, transfer):
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, STATUS.APPROVED)
        self.assertEqual(self.stock(), Decimal("10"))
        self.assertEqual(self.placed(), START)
        self.assertFalse(StockMovement.objects.exists())
        self.assertIsNone(transfer.lines.get().quantity_sent)
        shipped = AuditLog.objects.filter(action="transfer.shipped")
        self.assertFalse(shipped.exists())

    def test_ship_without_locations_takes_automatically(self):
        transfer = self.approved()
        self.ship(transfer)
        (out,) = movements_of(transfer)
        self.assertEqual(self.placed(), {"A-1": Decimal("5")})
        self.assertEqual(out.placement_sources, {
            "unplaced": "1.000",
            "locations": [
                self.source_of(self.b, "2.000"),
                self.source_of(self.a, "2.000"),
            ],
        })

    def test_ship_with_location_takes_only_there(self):
        transfer = self.approved()
        self.ship(transfer, locations=self.pick(self.a))
        (out,) = movements_of(transfer)
        self.assertEqual(
            self.placed(), {"A-1": Decimal("2"), "B-1": Decimal("2")}
        )
        self.assertEqual(out.placement_sources, {
            "unplaced": "0.000",
            "locations": [self.source_of(self.a, "5.000")],
        })
        self.assertEqual(transfer.lines.get().quantity_sent, Decimal("5"))

    def test_ship_short_place_rejected_under_lines(self):
        transfer = self.approved()
        message = self.assert_lines_error(
            lambda: self.ship(transfer, locations=self.pick(self.b))
        )
        self.assertIn(str(self.variant.pk), message)
        self.assert_not_shipped(transfer)

    def test_ship_place_of_other_warehouse_rejected(self):
        transfer = self.approved()
        other = make_location(self.wh2, "A-1")
        self.assert_lines_error(
            lambda: self.ship(transfer, locations=self.pick(other))
        )
        self.assert_not_shipped(transfer)

    def test_ship_variant_not_in_transfer_rejected(self):
        transfer = self.approved()
        other = make_stock_variant()
        self.assert_lines_error(
            lambda: self.ship(transfer, locations={other.pk: self.a.pk})
        )
        self.assert_not_shipped(transfer)

    def test_central_source_rejects_locations(self):
        transfer = services.request_transfer(
            actor=self.owner, kind=R2S,
            from_warehouse=self.central, to_warehouse=self.wh,
            owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )
        services.approve_transfer(actor=self.admin, transfer=transfer)
        self.assert_lines_error(
            lambda: services.ship_transfer(
                actor=self.admin, transfer=transfer, side=rules.PLATFORM,
                locations=self.pick(self.a),
            )
        )
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, STATUS.APPROVED)
        self.assertFalse(StockMovement.objects.exists())