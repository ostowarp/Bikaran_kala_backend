"""Security and guard tests of the seller transfer API."""

from apps.access.factories import add_member, make_store
from apps.inventory.models import StockMovement, StockTransfer
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stock.base import (
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.transfers.test_ship_receive_services import (
    R2S,
    S2P,
    FlowBase,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

INTERNAL = "seller_internal"
VIEW = "inventory.transfer.view"


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/transfers/"


def detail_url(store_id, transfer_id):
    return f"{list_url(store_id)}{transfer_id}/"


class ApiBase(FlowBase):
    def setUp(self):
        super().setUp()
        self.second = make_warehouse(self.store, "Second")

    def ends(self, kind):
        if kind == S2P:
            return self.wh, self.central
        if kind == R2S:
            return self.central, self.wh
        return self.wh, self.second

    def payload(self, kind=S2P, source=None, target=None,
                variant_id=None, quantity="2"):
        default_source, default_target = self.ends(kind)
        return {
            "kind": kind,
            "from_warehouse_id": (source or default_source).pk,
            "to_warehouse_id": (target or default_target).pk,
            "lines": [
                {
                    "variant_id": variant_id or self.variant.pk,
                    "quantity": quantity,
                }
            ],
        }

    def send(self, data, client=None):
        return (client or self.client).post(
            list_url(self.store.pk), data, format="json"
        )

    def requested(self, kind=S2P):
        source, target = self.ends(kind)
        return services.request_transfer(
            actor=self.owner, kind=kind,
            from_warehouse=source, to_warehouse=target, owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )

    def get_detail(self, transfer):
        response = self.client.get(detail_url(self.store.pk, transfer.pk))
        self.assertEqual(response.status_code, 200)
        return response.data


class HiddenIdentityTests(ApiBase):
    def test_seller_to_platform_hides_admin_steps(self):
        transfer = self.approved(S2P)
        self.stock(self.wh, 10)
        self.ship(transfer)
        self.receive(transfer)

        saved = self.reload(transfer)
        self.assertEqual(saved.approved_by_id, self.admin.pk)
        self.assertEqual(saved.received_by_id, self.admin.pk)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "received")
        self.assertIsNone(data["approved_by_id"])
        self.assertIsNone(data["received_by_id"])
        self.assertEqual(data["requested_by_id"], self.owner.pk)
        self.assertEqual(data["shipped_by_id"], self.owner.pk)

    def test_return_to_seller_hides_admin_steps(self):
        transfer = self.approved(R2S)
        self.stock(self.central, 10)
        self.ship(transfer)
        self.receive(transfer)

        saved = self.reload(transfer)
        self.assertEqual(saved.approved_by_id, self.admin.pk)
        self.assertEqual(saved.shipped_by_id, self.admin.pk)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "received")
        self.assertIsNone(data["approved_by_id"])
        self.assertIsNone(data["shipped_by_id"])
        self.assertEqual(data["received_by_id"], self.owner.pk)

    def test_rejected_transfer_hides_admin_but_shows_reason(self):
        transfer = self.requested(S2P)
        reason = "موجودی مرکزی کافی نیست"
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason=reason
        )

        saved = self.reload(transfer)
        self.assertEqual(saved.rejected_by_id, self.admin.pk)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "rejected")
        self.assertIsNone(data["rejected_by_id"])
        self.assertEqual(data["rejection_reason"], reason)
        self.assertIsNotNone(data["rejected_at"])

    def test_cancelled_transfer_shows_the_seller_user(self):
        transfer = self.requested(S2P)
        services.cancel_transfer(actor=self.owner, transfer=transfer)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(data["cancelled_by_id"], self.owner.pk)

    def test_list_also_hides_admin_ids(self):
        transfer = self.approved(S2P)
        self.assertEqual(
            self.reload(transfer).approved_by_id, self.admin.pk
        )

        response = self.client.get(list_url(self.store.pk))

        self.assertEqual(response.status_code, 200)
        row = response.data["results"][0]
        self.assertEqual(row["id"], transfer.pk)
        self.assertIsNone(row["approved_by_id"])


class CreateGuardTests(ApiBase):
    def test_instant_transfer_with_low_stock_changes_nothing(self):
        self.stock(self.wh, 1)

        response = self.send(self.payload(INTERNAL))

        self.assertEqual(response.status_code, 400)
        self.assertTrue(details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_seller_to_platform_target_must_be_central(self):
        response = self.send(self.payload(S2P, target=self.second))

        self.assertEqual(response.status_code, 400)
        self.assertIn("to_warehouse_id", details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_return_to_seller_source_must_be_central(self):
        response = self.send(self.payload(R2S, source=self.second))

        self.assertEqual(response.status_code, 400)
        self.assertIn("from_warehouse_id", details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_inactive_central_target_is_rejected(self):
        dead = make_warehouse(name="Dead", is_active=False)

        response = self.send(self.payload(S2P, target=dead))

        self.assertEqual(response.status_code, 400)
        keys = set(details(response))
        self.assertTrue({"warehouse_id", "to_warehouse_id"} & keys)
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_other_store_variant_is_rejected_like_a_missing_one(self):
        other_owner, other_store = make_store()
        foreign = make_stock_variant()
        make_store_product(other_store, foreign, other_owner)

        first = self.send(self.payload(S2P, variant_id=foreign.pk))
        missing = self.send(self.payload(S2P, variant_id=999999))

        self.assertEqual(first.status_code, 400)
        self.assertEqual(missing.status_code, 400)
        self.assertIn("lines", details(first))
        self.assertEqual(details(first), details(missing))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_same_source_and_target_is_rejected(self):
        response = self.send(
            self.payload(INTERNAL, source=self.wh, target=self.wh)
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_bad_quantity_is_rejected(self):
        for quantity in ("abc", "0", "-1"):
            with self.subTest(quantity=quantity):
                response = self.send(self.payload(S2P, quantity=quantity))

                self.assertEqual(response.status_code, 400)
                self.assertIn("lines", details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_unknown_line_field_is_rejected(self):
        data = self.payload(S2P)
        data["lines"][0]["price"] = 1000

        response = self.send(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("lines", details(response))
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_non_dict_body_is_rejected(self):
        response = self.send([1, 2])

        self.assertEqual(response.status_code, 400)

    def test_view_only_member_with_non_dict_body_gets_403(self):
        user, _ = add_member(self.store, [VIEW])

        response = self.send([1, 2], client=client_for(user))

        self.assertEqual(response.status_code, 403)

    def test_stranger_cannot_create(self):
        stranger, _ = make_store()

        response = self.send(self.payload(S2P), client=client_for(stranger))

        self.assertEqual(response.status_code, 404)
        self.assertEqual(StockTransfer.objects.count(), 0)

    def test_anonymous_cannot_create(self):
        response = self.send(self.payload(S2P), client=client_for())

        self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assertEqual(StockTransfer.objects.count(), 0)


class DetailGuardTests(ApiBase):
    def test_anonymous_cannot_get_detail(self):
        transfer = self.requested()

        response = client_for().get(detail_url(self.store.pk, transfer.pk))

        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_stranger_gets_404_on_detail(self):
        transfer = self.requested()
        stranger, _ = make_store()

        response = client_for(stranger).get(
            detail_url(self.store.pk, transfer.pk)
        )

        self.assertEqual(response.status_code, 404)

    def test_wrong_methods_on_detail_return_405(self):
        transfer = self.requested()
        url = detail_url(self.store.pk, transfer.pk)

        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    url, {}, format="json"
                )
                self.assertEqual(response.status_code, 405)