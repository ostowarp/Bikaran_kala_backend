"""Platform admin API of stocktakes: list and its filters."""

from apps.access.factories import add_platform_member, make_store, make_user
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

VIEW = "platform.inventory.stock.view"
UNRELATED = "platform.inventory.movement.view"
LIST_URL = "/api/v1/admin/stocktakes/"


class AdminStocktakeListApiTests(StocktakeFlowBase):
    """Three documents: ours, the central one and another store's."""

    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([VIEW])
        self.admin_client = client_for(self.staff)
        self.stock(self.wh, "10")
        self.platform_stock(self.central, "5")
        self.mine = self.start("full")
        self.central_doc = services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full"
        )
        self.theirs = self.other_store_stocktake()

    def other_store_stocktake(self):
        other_owner, self.other_store = make_store()
        variant = make_stock_variant()
        make_store_product(self.other_store, variant, other_owner)
        warehouse = make_warehouse(self.other_store, "Theirs")
        make_stock_item(
            warehouse, variant, owner=self.other_store, quantity=3
        )
        return services.start_stocktake(
            actor=other_owner, warehouse=warehouse, kind="full"
        )

    def get(self, query="", client=None):
        return (client or self.admin_client).get(f"{LIST_URL}{query}")

    def ids(self, response):
        return {row["id"] for row in response.data["results"]}

    def test_lists_all_stocktakes(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.ids(response),
            {self.mine.pk, self.central_doc.pk, self.theirs.pk},
        )

    def test_central_filter(self):
        response = self.get("?central=true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {self.central_doc.pk})

    def test_store_filter(self):
        ours = self.get(f"?store_id={self.store.pk}")
        theirs = self.get(f"?store_id={self.other_store.pk}")
        self.assertEqual(self.ids(ours), {self.mine.pk})
        self.assertEqual(self.ids(theirs), {self.theirs.pk})

    def test_store_with_central_is_rejected(self):
        response = self.get(f"?store_id={self.store.pk}&central=true")
        self.assertEqual(response.status_code, 400)
        self.assertIn("store_id", details(response))

    def test_central_false_does_not_block_store_filter(self):
        response = self.get(f"?store_id={self.store.pk}&central=false")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {self.mine.pk})

    def test_unknown_store_is_rejected(self):
        response = self.get("?store_id=999999")
        self.assertEqual(response.status_code, 400)
        self.assertIn("store_id", details(response))

    def test_warehouse_filter(self):
        response = self.get(f"?warehouse_id={self.central.pk}")
        self.assertEqual(self.ids(response), {self.central_doc.pk})

    def test_status_filter(self):
        services.cancel_stocktake(actor=self.owner, stocktake=self.mine)
        cancelled = self.get("?status=cancelled")
        counting = self.get("?status=counting")
        self.assertEqual(self.ids(cancelled), {self.mine.pk})
        self.assertEqual(
            self.ids(counting), {self.central_doc.pk, self.theirs.pk}
        )

    def test_kind_filter(self):
        services.cancel_stocktake(actor=self.owner, stocktake=self.mine)
        partial = self.start(
            "partial", lines=[{"variant": self.variant, "owner": self.store}]
        )
        self.assertEqual(self.ids(self.get("?kind=partial")), {partial.pk})
        self.assertEqual(
            self.ids(self.get("?kind=full")),
            {self.mine.pk, self.central_doc.pk, self.theirs.pk},
        )

    def test_bad_status_is_rejected(self):
        response = self.get("?status=bad")
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", details(response))

    def test_unknown_query_keys_are_ignored(self):
        response = self.get("?page=1&foo=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.ids(response)), 3)

    def test_store_owner_gets_403(self):
        self.assertEqual(self.get(client=self.client).status_code, 403)

    def test_plain_user_gets_403(self):
        client = client_for(make_user())
        self.assertEqual(self.get(client=client).status_code, 403)

    def test_unrelated_platform_permission_gets_403(self):
        user, _ = add_platform_member([UNRELATED])
        client = client_for(user)
        for query in ("", "?status=bad"):
            self.assertEqual(self.get(query, client=client).status_code, 403)

    def test_anonymous_is_rejected(self):
        response = self.get(client=client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_real_actor_ids_are_not_hidden(self):
        rows = {row["id"]: row for row in self.get().data["results"]}
        self.assertEqual(
            rows[self.central_doc.pk]["created_by_id"], self.admin.pk
        )
        self.assertEqual(rows[self.mine.pk]["created_by_id"], self.owner.pk)