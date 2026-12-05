"""Access rules and read side of the admin transfer API."""

from apps.access.factories import (
    add_member,
    add_platform_member,
    make_store,
    make_user,
)
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.transfers.test_ship_receive_services import (
    R2S,
    S2P,
    FlowBase,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

VIEW = "platform.inventory.stock.view"
ADJUST = "platform.inventory.stock.adjust"
MOVE = "platform.inventory.movement.view"
LIST_URL = "/api/v1/admin/transfers/"
REASON = "موجودی مرکزی کافی نیست"


def detail_url(transfer_id):
    return f"{LIST_URL}{transfer_id}/"


def seller_detail_url(store_id, transfer_id):
    return f"/api/v1/stores/{store_id}/transfers/{transfer_id}/"


class AdminApiBase(FlowBase):
    def setUp(self):
        super().setUp()
        self.admin, _ = add_platform_member([VIEW, ADJUST])
        self.viewer, _ = add_platform_member([VIEW])
        self.admin_client = client_for(self.admin)
        self.viewer_client = client_for(self.viewer)

    def requested(self, kind=S2P):
        if kind == S2P:
            source, target = self.wh, self.central
        else:
            source, target = self.central, self.wh
        return services.request_transfer(
            actor=self.owner, kind=kind,
            from_warehouse=source, to_warehouse=target, owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )

    def get_list(self, **query):
        return self.viewer_client.get(LIST_URL, query)

    def ids(self, response):
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def get_detail(self, transfer):
        response = self.viewer_client.get(detail_url(transfer.pk))
        self.assertEqual(response.status_code, 200)
        return response.data


class AdminAccessTests(AdminApiBase):
    def urls(self):
        transfer = self.requested()
        return LIST_URL, detail_url(transfer.pk)

    def test_anonymous_is_rejected(self):
        anonymous = client_for()
        for url in self.urls():
            self.assertIn(anonymous.get(url).status_code, UNAUTHENTICATED)

    def test_seller_owner_is_forbidden(self):
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_seller_member_with_transfer_permissions_is_forbidden(self):
        user, _ = add_member(
            self.store, ["inventory.transfer.view", "inventory.transfer.create"]
        )
        client = client_for(user)
        for url in self.urls():
            self.assertEqual(client.get(url).status_code, 403)

    def test_user_without_any_role_is_forbidden(self):
        client = client_for(make_user())
        for url in self.urls():
            self.assertEqual(client.get(url).status_code, 403)

    def test_platform_member_without_stock_view_is_forbidden(self):
        user, _ = add_platform_member([MOVE])
        client = client_for(user)
        for url in self.urls():
            self.assertEqual(client.get(url).status_code, 403)

    def test_view_permission_is_enough_to_read(self):
        transfer = self.requested()
        self.assertEqual(self.get_list().status_code, 200)
        self.assertEqual(
            self.viewer_client.get(detail_url(transfer.pk)).status_code, 200
        )

    def test_unknown_transfer_is_404_for_viewer_and_403_for_seller(self):
        url = detail_url(999999)
        self.assertEqual(self.viewer_client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_wrong_methods_are_405(self):
        transfer = self.requested()
        cases = (
            (LIST_URL, ("put", "patch", "delete")),
            (detail_url(transfer.pk), ("post", "put", "patch", "delete")),
        )
        for url, methods in cases:
            for method in methods:
                response = getattr(self.admin_client, method)(
                    url, {}, format="json"
                )
                self.assertEqual(response.status_code, 405, (url, method))


class AdminListTests(AdminApiBase):
    def test_list_is_paginated(self):
        self.requested()
        response = self.get_list()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data), {"count", "next", "previous", "results"}
        )
        self.assertEqual(response.data["count"], 1)

    def test_list_shows_the_transfers_of_a_seller(self):
        first = self.requested(S2P)
        second = self.requested(R2S)
        self.assertEqual(self.ids(self.get_list()), {first.pk, second.pk})

    def test_filter_by_status(self):
        kept = self.requested()
        refused = self.requested()
        services.reject_transfer(
            actor=self.admin, transfer=refused, reason=REASON
        )
        self.assertEqual(
            self.ids(self.get_list(status="requested")), {kept.pk}
        )
        self.assertEqual(
            self.ids(self.get_list(status="rejected")), {refused.pk}
        )

    def test_filter_by_kind(self):
        to_platform = self.requested(S2P)
        back = self.requested(R2S)
        self.assertEqual(
            self.ids(self.get_list(kind="seller_to_platform")),
            {to_platform.pk},
        )
        self.assertEqual(
            self.ids(self.get_list(kind="return_to_seller")), {back.pk}
        )

    def test_filter_by_warehouse(self):
        third = make_warehouse(self.store, "Third")
        plain = self.requested()
        from_third = services.request_transfer(
            actor=self.owner, kind=S2P,
            from_warehouse=third, to_warehouse=self.central, owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )
        self.assertEqual(
            self.ids(self.get_list(warehouse_id=third.pk)), {from_third.pk}
        )
        self.assertEqual(
            self.ids(self.get_list(warehouse_id=self.central.pk)),
            {plain.pk, from_third.pk},
        )

    def test_filter_by_store_and_platform(self):
        mine = self.requested()
        _, other = make_store()
        self.assertEqual(
            self.ids(self.get_list(store=self.store.pk)), {mine.pk}
        )
        self.assertEqual(self.ids(self.get_list(store=other.pk)), set())
        self.assertEqual(self.ids(self.get_list(owner="platform")), set())

    def test_store_and_platform_together_are_rejected(self):
        response = self.get_list(owner="platform", store=self.store.pk)
        self.assertEqual(response.status_code, 400)
        self.assertIn("store", details(response))

    def test_bad_filters_are_400(self):
        cases = (
            ({"status": "bogus"}, "status"),
            ({"kind": "bogus"}, "kind"),
            ({"warehouse_id": "abc"}, "warehouse_id"),
            ({"owner": "seller"}, "owner"),
            ({"store": 999999}, "store"),
        )
        for query, key in cases:
            response = self.get_list(**query)
            self.assertEqual(response.status_code, 400, query)
            self.assertIn(key, details(response))


class AdminDetailTests(AdminApiBase):
    def test_detail_shows_lines_and_owner(self):
        transfer = self.requested()
        data = self.get_detail(transfer)
        self.assertEqual(data["id"], transfer.pk)
        self.assertEqual(data["status"], "requested")
        self.assertEqual(data["owner_store_id"], self.store.pk)
        self.assertEqual(len(data["lines"]), 1)

    def test_seller_to_platform_shows_every_user_id(self):
        transfer = self.approved(S2P)
        self.stock(self.wh, 10)
        self.ship(transfer)
        self.receive(transfer)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "received")
        self.assertEqual(data["requested_by_id"], self.owner.pk)
        self.assertEqual(data["approved_by_id"], self.admin.pk)
        self.assertEqual(data["shipped_by_id"], self.owner.pk)
        self.assertEqual(data["received_by_id"], self.admin.pk)

    def test_return_to_seller_shows_every_user_id(self):
        transfer = self.approved(R2S)
        self.stock(self.central, 10)
        self.ship(transfer)
        self.receive(transfer)

        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "received")
        self.assertEqual(data["requested_by_id"], self.owner.pk)
        self.assertEqual(data["approved_by_id"], self.admin.pk)
        self.assertEqual(data["shipped_by_id"], self.admin.pk)
        self.assertEqual(data["received_by_id"], self.owner.pk)

    def test_rejected_transfer_shows_admin_and_reason(self):
        transfer = self.requested()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason=REASON
        )
        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "rejected")
        self.assertEqual(data["rejected_by_id"], self.admin.pk)
        self.assertEqual(data["rejection_reason"], REASON)

    def test_cancelled_transfer_shows_the_seller(self):
        transfer = self.requested()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        data = self.get_detail(transfer)
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(data["cancelled_by_id"], self.owner.pk)

    def test_seller_api_hides_what_admin_api_shows(self):
        transfer = self.approved(S2P)
        seller = self.client.get(
            seller_detail_url(self.store.pk, transfer.pk)
        )
        self.assertEqual(seller.status_code, 200)
        self.assertIsNone(seller.data["approved_by_id"])
        self.assertEqual(
            self.get_detail(transfer)["approved_by_id"], self.admin.pk
        )