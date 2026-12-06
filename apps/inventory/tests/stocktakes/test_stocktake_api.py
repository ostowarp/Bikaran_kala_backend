"""Seller API of stocktakes: list, details and lines (read side)."""

from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.access.factories import add_member, make_store
from apps.catalog.factories import make_unit
from apps.inventory.models import Stocktake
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

VIEW = "inventory.stocktake.view"
UNRELATED = "inventory.transfer.view"


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/stocktakes/"


def detail_url(store_id, stocktake_id):
    return f"{list_url(store_id)}{stocktake_id}/"


def lines_url(store_id, stocktake_id):
    return f"{detail_url(store_id, stocktake_id)}lines/"


class StocktakeApiBase(StocktakeFlowBase):
    """The store warehouse holds 10 of self.variant and 4 of self.second."""

    def setUp(self):
        super().setUp()
        self.stock(self.wh, "10")
        self.second = self.extra_variant()
        self.stock(self.wh, "4", self.second)

    def get(self, url, client=None, **query):
        return (client or self.client).get(url, query)

    def ids(self, response):
        return [row["id"] for row in response.data["results"]]

    def cancel(self, stocktake):
        services.cancel_stocktake(actor=self.owner, stocktake=stocktake)

    def other_stocktake(self):
        """A stocktake of another store."""
        other_owner, other_store = make_store()
        variant = make_stock_variant()
        make_store_product(other_store, variant, other_owner)
        warehouse = make_warehouse(other_store, "Theirs")
        make_stock_item(warehouse, variant, owner=other_store, quantity="3")
        return services.start_stocktake(
            actor=other_owner, warehouse=warehouse, kind="full"
        )

    def central_stocktake(self):
        """A stocktake of a central (platform) warehouse."""
        self.platform_stock(self.central, "5")
        return services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full"
        )


class StocktakeListApiTests(StocktakeApiBase):
    def test_lists_own_stocktakes(self):
        stocktake = self.start()
        response = self.get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(row["id"], stocktake.pk)
        self.assertEqual(row["warehouse"]["id"], self.wh.pk)
        self.assertEqual(row["kind"], "full")
        self.assertEqual(row["status"], "counting")
        self.assertEqual(row["status_label"], Stocktake.Status.COUNTING.label)
        self.assertEqual(row["created_by_id"], self.owner.pk)
        self.assertIsNone(row["applied_by_id"])

    def test_empty_list(self):
        response = self.get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_other_store_and_central_stocktakes_are_not_listed(self):
        self.other_stocktake()
        self.central_stocktake()
        mine = self.start()
        response = self.get(list_url(self.store.pk))
        self.assertEqual(self.ids(response), [mine.pk])

    def test_newest_first(self):
        first = self.start()
        self.cancel(first)
        second = self.start()
        response = self.get(list_url(self.store.pk))
        self.assertEqual(self.ids(response), [second.pk, first.pk])

    def test_pagination(self):
        first = self.start()
        self.cancel(first)
        second = self.start()
        response = self.get(list_url(self.store.pk), page_size=1)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(self.ids(response), [second.pk])

    def test_filter_by_status(self):
        cancelled = self.start()
        self.cancel(cancelled)
        counting = self.start()
        response = self.get(list_url(self.store.pk), status="cancelled")
        self.assertEqual(self.ids(response), [cancelled.pk])
        response = self.get(list_url(self.store.pk), status="counting")
        self.assertEqual(self.ids(response), [counting.pk])

    def test_filter_by_kind(self):
        full = self.start()
        self.cancel(full)
        partial = self.start(
            kind="partial",
            lines=[{"variant": self.variant, "owner": self.store}],
        )
        response = self.get(list_url(self.store.pk), kind="partial")
        self.assertEqual(self.ids(response), [partial.pk])
        response = self.get(list_url(self.store.pk), kind="full")
        self.assertEqual(self.ids(response), [full.pk])

    def test_filter_by_warehouse(self):
        other_wh = make_warehouse(self.store, "Second")
        self.stock(other_wh, "3")
        in_first = self.start()
        in_second = self.start(warehouse=other_wh)
        response = self.get(list_url(self.store.pk), warehouse_id=other_wh.pk)
        self.assertEqual(self.ids(response), [in_second.pk])
        response = self.get(list_url(self.store.pk), warehouse_id=self.wh.pk)
        self.assertEqual(self.ids(response), [in_first.pk])

    def test_invalid_filters_get_400(self):
        cases = (
            ("status", "bogus"),
            ("kind", "bogus"),
            ("warehouse_id", "0"),
            ("warehouse_id", "abc"),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                response = self.get(list_url(self.store.pk), **{key: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(key, details(response))

    def test_unknown_query_keys_are_ignored(self):
        response = self.get(list_url(self.store.pk), foo="1")
        self.assertEqual(response.status_code, 200)


class StocktakeDetailApiTests(StocktakeApiBase):
    def test_detail_with_line_totals(self):
        stocktake = self.start()
        url = detail_url(self.store.pk, stocktake.pk)
        data = self.get(url).data
        self.assertEqual(data["id"], stocktake.pk)
        self.assertEqual(data["warehouse"]["id"], self.wh.pk)
        self.assertEqual(
            (data["line_count"], data["counted_count"], data["discrepancy_count"]),
            (2, 0, 0),
        )
        self.count(stocktake, (self.line(stocktake), "8", "recounted twice"))
        data = self.get(url).data
        self.assertEqual(
            (data["line_count"], data["counted_count"], data["discrepancy_count"]),
            (2, 1, 1),
        )
        self.count(
            stocktake, (self.line(stocktake, self.second), "4", "recounted twice")
        )
        data = self.get(url).data
        self.assertEqual(
            (data["line_count"], data["counted_count"], data["discrepancy_count"]),
            (2, 2, 1),
        )

    def test_actor_ids_are_real_members_of_the_seller(self):
        sara, _ = add_member(self.store, [VIEW])
        stocktake = services.start_stocktake(
            actor=sara, warehouse=self.wh, kind="full"
        )
        self.count(
            stocktake,
            (self.line(stocktake), "10"),
            (self.line(stocktake, self.second), "4"),
        )
        services.submit_stocktake(actor=sara, stocktake=stocktake)
        services.apply_stocktake(actor=self.owner, stocktake=stocktake)
        data = self.get(detail_url(self.store.pk, stocktake.pk)).data
        self.assertEqual(data["status"], "applied")
        self.assertEqual(data["created_by_id"], sara.pk)
        self.assertEqual(data["submitted_by_id"], sara.pk)
        self.assertEqual(data["applied_by_id"], self.owner.pk)
        self.assertIsNone(data["rejected_by_id"])
        self.assertIsNone(data["cancelled_by_id"])

    def test_other_store_stocktake_looks_like_a_missing_one(self):
        theirs = self.other_stocktake()
        other = self.get(detail_url(self.store.pk, theirs.pk))
        missing = self.get(detail_url(self.store.pk, 999999))
        self.assertEqual(other.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(other.data, missing.data)

    def test_central_stocktake_looks_like_a_missing_one(self):
        central = self.central_stocktake()
        response = self.get(detail_url(self.store.pk, central.pk))
        missing = self.get(detail_url(self.store.pk, 999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data, missing.data)


class StocktakeLinesApiTests(StocktakeApiBase):
    def rows(self, response):
        return {row["variant"]["id"]: row for row in response.data["results"]}

    def test_line_fields(self):
        stocktake = self.start()
        response = self.get(lines_url(self.store.pk, stocktake.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        row = self.rows(response)[self.variant.pk]
        self.assertEqual(Decimal(row["expected_quantity"]), Decimal("10"))
        self.assertIsNone(row["counted_quantity"])
        self.assertIsNone(row["discrepancy"])
        self.assertEqual(row["owner_store_id"], self.store.pk)
        self.assertIsNone(row["unit"])
        self.assertEqual(row["note"], "")

    def test_unit_of_the_product_is_shown(self):
        unit = make_unit(code="kg-test", symbol="kg", allows_decimal=True)
        variant = make_stock_variant(unit=unit)
        make_store_product(self.store, variant, self.owner)
        other_wh = make_warehouse(self.store, "Second")
        self.stock(other_wh, "2", variant)
        stocktake = self.start(warehouse=other_wh)
        response = self.get(lines_url(self.store.pk, stocktake.pk))
        row = self.rows(response)[variant.pk]
        self.assertEqual(row["unit"]["code"], "kg-test")
        self.assertEqual(row["unit"]["symbol"], "kg")
        self.assertTrue(row["unit"]["allows_decimal"])

    def test_counted_line_shows_the_discrepancy(self):
        stocktake = self.start()
        self.count(stocktake, (self.line(stocktake), "8", "recounted twice"))
        response = self.get(lines_url(self.store.pk, stocktake.pk))
        row = self.rows(response)[self.variant.pk]
        self.assertEqual(Decimal(row["counted_quantity"]), Decimal("8"))
        self.assertEqual(Decimal(row["discrepancy"]), Decimal("-2"))
        self.assertEqual(row["note"], "recounted twice")

    def test_lines_are_ordered_by_id(self):
        stocktake = self.start()
        response = self.get(lines_url(self.store.pk, stocktake.pk))
        ids = self.ids(response)
        self.assertEqual(ids, sorted(ids))

    def test_only_uncounted(self):
        stocktake = self.start()
        self.count(stocktake, (self.line(stocktake), "10"))
        url = lines_url(self.store.pk, stocktake.pk)
        response = self.get(url, only_uncounted="true")
        self.assertEqual(list(self.rows(response)), [self.second.pk])
        response = self.get(url, only_uncounted="false")
        self.assertEqual(response.data["count"], 2)

    def test_only_discrepancy(self):
        stocktake = self.start()
        self.count(
            stocktake,
            (self.line(stocktake), "8", "recounted twice"),
            (self.line(stocktake, self.second), "4"),
        )
        url = lines_url(self.store.pk, stocktake.pk)
        response = self.get(url, only_discrepancy="true")
        self.assertEqual(list(self.rows(response)), [self.variant.pk])

    def test_a_zero_count_is_counted_not_uncounted(self):
        stocktake = self.start()
        self.count(stocktake, (self.line(stocktake), "0", "shelf is empty"))
        url = lines_url(self.store.pk, stocktake.pk)
        response = self.get(url, only_uncounted="true")
        self.assertEqual(list(self.rows(response)), [self.second.pk])
        response = self.get(url, only_discrepancy="true")
        self.assertEqual(list(self.rows(response)), [self.variant.pk])

    def test_both_filters_together_get_400(self):
        stocktake = self.start()
        response = self.get(
            lines_url(self.store.pk, stocktake.pk),
            only_uncounted="true",
            only_discrepancy="true",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("only_discrepancy", details(response))

    def test_invalid_filter_value_gets_400(self):
        stocktake = self.start()
        response = self.get(
            lines_url(self.store.pk, stocktake.pk), only_uncounted="maybe"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("only_uncounted", details(response))

    def test_pagination(self):
        stocktake = self.start()
        response = self.get(lines_url(self.store.pk, stocktake.pk), page_size=1)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)

    def test_other_store_lines_look_like_a_missing_stocktake(self):
        theirs = self.other_stocktake()
        other = self.get(lines_url(self.store.pk, theirs.pk))
        missing = self.get(lines_url(self.store.pk, 999999))
        self.assertEqual(other.status_code, 404)
        self.assertEqual(other.data, missing.data)

    def test_query_count_does_not_grow_with_line_count(self):
        small = self.start()
        other_wh = make_warehouse(self.store, "Second")
        for _ in range(5):
            self.stock(other_wh, "2", self.extra_variant())
        big = self.start(warehouse=other_wh)
        with CaptureQueriesContext(connection) as few:
            small_response = self.get(lines_url(self.store.pk, small.pk))
        with CaptureQueriesContext(connection) as many:
            big_response = self.get(lines_url(self.store.pk, big.pk))
        self.assertEqual(small_response.data["count"], 2)
        self.assertEqual(big_response.data["count"], 5)
        self.assertEqual(len(few), len(many))


class StocktakeReadSecurityTests(StocktakeApiBase):
    def urls(self, stocktake):
        return (
            list_url(self.store.pk),
            detail_url(self.store.pk, stocktake.pk),
            lines_url(self.store.pk, stocktake.pk),
        )

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        stocktake = self.start()
        for url in self.urls(stocktake):
            with self.subTest(url=url):
                response = self.get(url, client=client_for(stranger))
                self.assertEqual(response.status_code, 404)

    def test_member_without_view_permission_gets_403(self):
        user, _ = add_member(self.store, [UNRELATED])
        stocktake = self.start()
        for url in self.urls(stocktake):
            with self.subTest(url=url):
                response = self.get(url, client=client_for(user))
                self.assertEqual(response.status_code, 403)

    def test_member_with_view_permission_can_read(self):
        user, _ = add_member(self.store, [VIEW])
        stocktake = self.start()
        for url in self.urls(stocktake):
            with self.subTest(url=url):
                response = self.get(url, client=client_for(user))
                self.assertEqual(response.status_code, 200)

    def test_unauthenticated_user_is_rejected(self):
        stocktake = self.start()
        for url in self.urls(stocktake):
            with self.subTest(url=url):
                response = self.get(url, client=client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_wrong_methods_get_405(self):
        stocktake = self.start()
        list_, detail, lines = self.urls(stocktake)
        cases = [(list_, m) for m in ("put", "patch", "delete")]
        cases += [(u, m) for u in (detail, lines)
                  for m in ("post", "put", "patch", "delete")]
        for url, method in cases:
            with self.subTest(url=url, method=method):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 405)
        self.assertEqual(self.reload(stocktake).status, "counting")