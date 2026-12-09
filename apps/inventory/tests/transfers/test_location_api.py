"""API: where the goods of a transfer are taken from (location_id)."""
from decimal import Decimal

from apps.access.factories import make_user
from apps.inventory.models import StockMovement, StockTransfer
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.api_base import details
from apps.inventory.tests.stock.base import (
    make_stock_variant, make_store_product,
)
from apps.inventory.tests.transfers.base import STATUS
from apps.inventory.tests.transfers.test_location_services import (
    LocationBase, R2S, S2P, START,
)
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

INTERNAL = "seller_internal"
AFTER_A = {"A-1": Decimal("2"), "B-1": Decimal("2")}


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/transfers/"


def ship_url(store_id, transfer_id):
    return f"{list_url(store_id)}{transfer_id}/ship/"


class ApiBase(LocationBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user()
        self.central = make_warehouse(name="Central")

    def assert_untouched(self):
        self.assertEqual(self.stock(), Decimal("10"))
        self.assertEqual(self.placed(), START)
        self.assertFalse(StockMovement.objects.exists())

    def assert_lines_rejected(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertIn("lines", details(response))


class CreateApiTests(ApiBase):
    def body(self, quantity="5", **line):
        row = {"variant_id": self.variant.pk, "quantity": quantity, **line}
        return {
            "kind": INTERNAL,
            "from_warehouse_id": self.wh.pk,
            "to_warehouse_id": self.wh2.pk,
            "lines": [row],
        }

    def create(self, data):
        url = list_url(self.store.pk)
        return self.client.post(url, data, format="json")

    def assert_rejected(self, response):
        self.assert_lines_rejected(response)
        self.assertFalse(StockTransfer.objects.exists())
        self.assert_untouched()

    def test_location_id_takes_from_that_place(self):
        response = self.create(self.body(location_id=self.a.pk))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.placed(), AFTER_A)
        self.assertEqual(self.stock(), Decimal("5"))

    def test_without_location_id_takes_automatically(self):
        response = self.create(self.body())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.placed(), {"A-1": Decimal("5")})
        self.assertEqual(self.stock(), Decimal("5"))

    def test_short_place_is_rejected(self):
        response = self.create(self.body(location_id=self.b.pk))
        self.assert_rejected(response)

    def test_place_of_other_warehouse_is_rejected(self):
        other = make_location(self.wh2, "A-1")
        response = self.create(self.body(location_id=other.pk))
        self.assert_rejected(response)

    def test_workflow_kinds_refuse_location_id(self):
        cases = (
            (S2P, self.wh.pk, self.central.pk),
            (R2S, self.central.pk, self.wh.pk),
        )
        for kind, source, target in cases:
            with self.subTest(kind=kind):
                data = self.body(location_id=self.a.pk)
                data.update(
                    kind=kind, from_warehouse_id=source,
                    to_warehouse_id=target,
                )
                self.assert_rejected(self.create(data))

    def test_bad_location_id_is_rejected(self):
        for value in (0, "x", None):
            with self.subTest(value=value):
                response = self.create(self.body(location_id=value))
                self.assert_rejected(response)


class ShipApiTests(ApiBase):
    def approved(self):
        transfer = services.request_transfer(
            actor=self.owner, kind=S2P,
            from_warehouse=self.wh, to_warehouse=self.central,
            owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )
        services.approve_transfer(actor=self.admin, transfer=transfer)
        return transfer

    def ship(self, transfer, body=None):
        url = ship_url(self.store.pk, transfer.pk)
        data = {} if body is None else body
        return self.client.post(url, data, format="json")

    def row(self, location=None, **extra):
        place = location or self.a
        return {
            "variant_id": self.variant.pk, "location_id": place.pk,
            **extra,
        }

    def assert_rejected(self, response, transfer):
        self.assert_lines_rejected(response)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, STATUS.APPROVED)
        self.assert_untouched()

    def test_body_takes_from_that_place(self):
        transfer = self.approved()
        response = self.ship(transfer, {"lines": [self.row()]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "shipped")
        self.assertEqual(self.placed(), AFTER_A)

    def test_empty_body_takes_automatically(self):
        transfer = self.approved()
        response = self.ship(transfer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.placed(), {"A-1": Decimal("5")})

    def test_short_place_is_rejected(self):
        transfer = self.approved()
        body = {"lines": [self.row(self.b)]}
        self.assert_rejected(self.ship(transfer, body), transfer)

    def test_place_of_other_warehouse_is_rejected(self):
        transfer = self.approved()
        other = make_location(self.wh2, "A-1")
        body = {"lines": [self.row(other)]}
        self.assert_rejected(self.ship(transfer, body), transfer)

    def test_variant_not_in_transfer_is_rejected(self):
        transfer = self.approved()
        other = make_stock_variant()
        make_store_product(self.store, other, self.owner)
        body = {"lines": [{"variant_id": other.pk,
                           "location_id": self.a.pk}]}
        self.assert_rejected(self.ship(transfer, body), transfer)

    def test_repeated_variant_is_rejected(self):
        transfer = self.approved()
        body = {"lines": [self.row(), self.row(self.b)]}
        self.assert_rejected(self.ship(transfer, body), transfer)

    def test_same_place_twice_is_rejected(self):
        transfer = self.approved()
        body = {"lines": [self.row(), self.row()]}
        self.assert_rejected(self.ship(transfer, body), transfer)

    def test_bad_bodies_are_rejected(self):
        transfer = self.approved()
        bodies = (
            {"lines": []},
            {"lines": [self.row(x=1)]},
            {"lines": [{"variant_id": self.variant.pk}]},
            {"lines": [{"location_id": self.a.pk}]},
        )
        for body in bodies:
            with self.subTest(body=body):
                response = self.ship(transfer, body)
                self.assert_rejected(response, transfer)