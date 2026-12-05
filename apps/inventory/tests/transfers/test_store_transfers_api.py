"""API tests for seller stock transfers."""

from django.test import TestCase

from apps.access.factories import add_member, make_store
from apps.inventory.models import StockTransfer
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.transfers.base import make_transfer
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services


VIEW = "inventory.transfer.view"
CREATE = "inventory.transfer.create"
APPROVE = "inventory.transfer.approve"

S2P = StockTransfer.Kind.SELLER_TO_PLATFORM
R2S = StockTransfer.Kind.RETURN_TO_SELLER
INTERNAL = StockTransfer.Kind.SELLER_INTERNAL
REQUESTED = StockTransfer.Status.REQUESTED
RECEIVED = StockTransfer.Status.RECEIVED


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/transfers/"


def detail_url(store_id, transfer_id):
    return f"{list_url(store_id)}{transfer_id}/"


class StoreTransferApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)

        self.wh = make_warehouse(self.store, "Seller A")
        self.second_wh = make_warehouse(self.store, "Seller B")
        self.central = make_warehouse(name="Central")

        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.owner)

    def payload(
        self,
        kind=S2P,
        from_warehouse=None,
        to_warehouse=None,
        variant=None,
    ):
        if from_warehouse is None:
            from_warehouse = self.wh.pk
        if to_warehouse is None:
            to_warehouse = self.central.pk

        return {
            "kind": kind,
            "from_warehouse_id": from_warehouse,
            "to_warehouse_id": to_warehouse,
            "lines": [
                {
                    "variant_id": (variant or self.variant).pk,
                    "quantity": "2",
                }
            ],
        }

    def create_request(self, kind=S2P):
        if kind == S2P:
            source, target = self.wh, self.central
        else:
            source, target = self.central, self.wh

        return services.request_transfer(
            actor=self.owner,
            kind=kind,
            from_warehouse=source,
            to_warehouse=target,
            owner=self.store,
            lines=[{"variant": self.variant, "quantity": "2"}],
        )

    def test_owner_can_list_transfers(self):
        self.create_request()

        response = self.client.get(list_url(self.store.pk))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["kind"], S2P)

    def test_list_can_filter_by_kind(self):
        self.create_request(S2P)
        self.create_request(R2S)

        response = self.client.get(
            f"{list_url(self.store.pk)}?kind={R2S}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["kind"], R2S)

    def test_list_can_filter_by_status(self):
        self.create_request()

        response = self.client.get(
            f"{list_url(self.store.pk)}?status={REQUESTED}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_list_can_filter_by_warehouse(self):
        self.create_request()

        response = self.client.get(
            f"{list_url(self.store.pk)}?warehouse_id={self.wh.pk}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_list_is_paginated(self):
        self.create_request()
        self.create_request(R2S)

        response = self.client.get(
            f"{list_url(self.store.pk)}?page_size=1"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

    def test_invalid_list_filter_returns_400(self):
        response = self.client.get(
            f"{list_url(self.store.pk)}?status=unknown"
        )

        self.assertEqual(response.status_code, 400)

    def test_owner_can_get_transfer_detail(self):
        transfer = self.create_request()

        response = self.client.get(
            detail_url(self.store.pk, transfer.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], transfer.pk)
        self.assertEqual(response.data["owner_store_id"], self.store.pk)

    def test_transfer_of_another_store_returns_404(self):
        stranger, other_store = make_store()
        other_wh = make_warehouse(other_store, "Other")
        other_central = make_warehouse(name="Other Central")
        transfer = make_transfer(
            from_warehouse=other_wh,
            to_warehouse=other_central,
            requested_by=stranger,
            owner=other_store,
        )

        response = self.client.get(
            detail_url(self.store.pk, transfer.pk)
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_transfer_returns_404(self):
        response = self.client.get(
            detail_url(self.store.pk, 999999)
        )

        self.assertEqual(response.status_code, 404)

    def test_seller_to_platform_creates_request(self):
        response = self.client.post(
            list_url(self.store.pk),
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], S2P)
        self.assertEqual(response.data["status"], REQUESTED)
        self.assertEqual(response.data["owner_store_id"], self.store.pk)

    def test_return_to_seller_creates_request(self):
        response = self.client.post(
            list_url(self.store.pk),
            self.payload(
                kind=R2S,
                from_warehouse=self.central.pk,
                to_warehouse=self.wh.pk,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], R2S)
        self.assertEqual(response.data["status"], REQUESTED)

    def test_seller_internal_creates_instant_transfer(self):
        make_stock_item(self.wh, self.variant, self.store, "10")

        response = self.client.post(
            list_url(self.store.pk),
            self.payload(
                kind=INTERNAL,
                from_warehouse=self.wh.pk,
                to_warehouse=self.second_wh.pk,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], INTERNAL)
        self.assertEqual(response.data["status"], RECEIVED)

    def test_platform_internal_is_not_allowed(self):
        response = self.client.post(
            list_url(self.store.pk),
            self.payload(kind="platform_internal"),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_unknown_kind_is_rejected(self):
        response = self.client.post(
            list_url(self.store.pk),
            self.payload(kind="unknown"),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_unknown_owner_field_is_rejected(self):
        data = self.payload()
        data["owner"] = self.store.pk

        response = self.client.post(
            list_url(self.store.pk),
            data,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_duplicate_variant_is_rejected(self):
        data = self.payload()
        data["lines"].append(data["lines"][0].copy())

        response = self.client.post(
            list_url(self.store.pk),
            data,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_other_store_warehouse_is_rejected(self):
        _, other_store = make_store()
        other_wh = make_warehouse(other_store, "Not mine")

        response = self.client.post(
            list_url(self.store.pk),
            self.payload(from_warehouse=other_wh.pk),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_view_permission_can_list(self):
        user, _ = add_member(self.store, [VIEW])

        response = client_for(user).get(list_url(self.store.pk))

        self.assertEqual(response.status_code, 200)

    def test_view_only_member_cannot_create(self):
        user, _ = add_member(self.store, [VIEW])

        response = client_for(user).post(
            list_url(self.store.pk),
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_create_permission_cannot_make_instant_transfer(self):
        user, _ = add_member(self.store, [CREATE])

        response = client_for(user).post(
            list_url(self.store.pk),
            self.payload(
                kind=INTERNAL,
                from_warehouse=self.wh.pk,
                to_warehouse=self.second_wh.pk,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_approve_permission_can_make_instant_transfer(self):
        user, _ = add_member(self.store, [APPROVE])
        make_stock_item(self.wh, self.variant, self.store, "10")

        response = client_for(user).post(
            list_url(self.store.pk),
            self.payload(
                kind=INTERNAL,
                from_warehouse=self.wh.pk,
                to_warehouse=self.second_wh.pk,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_stranger_cannot_list_store_transfers(self):
        stranger, _ = make_store()

        response = client_for(stranger).get(list_url(self.store.pk))

        self.assertEqual(response.status_code, 404)

    def test_missing_store_returns_404(self):
        response = self.client.get(list_url(999999))

        self.assertEqual(response.status_code, 404)

    def test_anonymous_cannot_list_transfers(self):
        response = client_for().get(list_url(self.store.pk))

        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_wrong_methods_on_list_return_405(self):
        url = list_url(self.store.pk)

        for method in ("put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    url, {}, format="json"
                )
                self.assertEqual(response.status_code, 405)

    def test_multipart_body_is_rejected(self):
        response = self.client.post(
            list_url(self.store.pk),
            {"kind": S2P},
            format="multipart",
        )

        self.assertEqual(response.status_code, 415)