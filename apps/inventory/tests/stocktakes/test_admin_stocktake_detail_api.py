"""Platform admin API of stocktakes: details and lines."""

from decimal import Decimal

from apps.access.factories import add_platform_member, make_user
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

VIEW = "platform.inventory.stock.view"
UNRELATED = "platform.inventory.movement.view"
MISSING_ID = 999999


def detail_url(pk):
    return f"/api/v1/admin/stocktakes/{pk}/"


def lines_url(pk):
    return f"/api/v1/admin/stocktakes/{pk}/lines/"


class AdminStocktakeDetailApiTests(StocktakeFlowBase):
    """A central document and a seller document with three lines."""

    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([VIEW])
        self.admin_client = client_for(self.staff)
        self.variant_b = self.extra_variant()
        self.variant_c = self.extra_variant()
        self.stock(self.wh, "10")
        self.stock(self.wh, "4", variant=self.variant_b)
        self.stock(self.wh, "2", variant=self.variant_c)
        self.platform_stock(self.central, "5")
        self.mine = self.start("full")
        self.central_doc = services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full"
        )
        self.line_a = self.line(self.mine)
        self.line_b = self.line(self.mine, self.variant_b)
        self.line_c = self.line(self.mine, self.variant_c)

    def get(self, url, client=None):
        return (client or self.admin_client).get(url)

    def count_some(self):
        """Line a is equal, line b differs, line c stays not counted."""
        self.count(
            self.mine,
            (self.line_a, Decimal("10")),
            (self.line_b, Decimal("6"), "six found, four expected"),
        )

    def ids(self, response):
        return {row["id"] for row in response.data["results"]}

    def rows(self, response):
        return {row["id"]: row for row in response.data["results"]}

    def test_detail_of_central_document(self):
        response = self.get(detail_url(self.central_doc.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.central_doc.pk)
        self.assertEqual(response.data["status"], "counting")
        self.assertEqual(response.data["created_by_id"], self.admin.pk)
        self.assertEqual(response.data["line_count"], 1)
        self.assertEqual(response.data["counted_count"], 0)
        self.assertEqual(response.data["discrepancy_count"], 0)

    def test_detail_of_seller_document(self):
        response = self.get(detail_url(self.mine.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.mine.pk)
        self.assertEqual(response.data["created_by_id"], self.owner.pk)
        self.assertEqual(response.data["line_count"], 3)

    def test_detail_shows_platform_staff_id_on_seller_document(self):
        second = make_warehouse(self.store, "Second")
        self.stock(second, "3")
        doc = services.start_stocktake(
            actor=self.staff, warehouse=second, kind="full"
        )
        response = self.get(detail_url(doc.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["created_by_id"], self.staff.pk)

    def test_detail_counters(self):
        self.count_some()
        data = self.get(detail_url(self.mine.pk)).data
        self.assertEqual(data["line_count"], 3)
        self.assertEqual(data["counted_count"], 2)
        self.assertEqual(data["discrepancy_count"], 1)

    def test_zero_count_is_counted_and_a_discrepancy(self):
        self.count_some()
        self.count(self.mine, (self.line_c, Decimal("0"), "nothing left"))
        data = self.get(detail_url(self.mine.pk)).data
        self.assertEqual(data["counted_count"], 3)
        self.assertEqual(data["discrepancy_count"], 2)

    def test_detail_missing_is_404(self):
        response = self.get(detail_url(MISSING_ID))
        self.assertEqual(response.status_code, 404)

    def test_lines_list_all(self):
        response = self.get(lines_url(self.mine.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.ids(response),
            {self.line_a.pk, self.line_b.pk, self.line_c.pk},
        )

    def test_lines_do_not_mix_documents(self):
        response = self.get(lines_url(self.central_doc.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.ids(response), {self.platform_line(self.central_doc).pk}
        )

    def test_lines_values(self):
        self.count_some()
        rows = self.rows(self.get(lines_url(self.mine.pk)))
        row_b = rows[self.line_b.pk]
        self.assertEqual(Decimal(row_b["expected_quantity"]), Decimal("4"))
        self.assertEqual(Decimal(row_b["counted_quantity"]), Decimal("6"))
        row_c = rows[self.line_c.pk]
        self.assertIsNone(row_c["counted_quantity"])
        self.assertIsNone(row_c["discrepancy"])
        row_a = rows[self.line_a.pk]
        self.assertEqual(Decimal(row_a["discrepancy"]), Decimal("0"))

    def test_only_uncounted(self):
        self.count_some()
        response = self.get(lines_url(self.mine.pk) + "?only_uncounted=true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {self.line_c.pk})

    def test_only_discrepancy(self):
        self.count_some()
        url = lines_url(self.mine.pk) + "?only_discrepancy=true"
        response = self.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {self.line_b.pk})

    def test_invalid_filter_value_is_400(self):
        response = self.get(lines_url(self.mine.pk) + "?only_uncounted=bad")
        self.assertEqual(response.status_code, 400)
        self.assertIn("only_uncounted", details(response))

    def test_both_filters_together_is_400(self):
        url = lines_url(self.mine.pk)
        url += "?only_uncounted=true&only_discrepancy=true"
        response = self.get(url)
        self.assertEqual(response.status_code, 400)
        self.assertIn("only_discrepancy", details(response))

    def test_lines_missing_stocktake_is_404_before_filters(self):
        url = lines_url(MISSING_ID) + "?only_uncounted=bad"
        response = self.get(url)
        self.assertEqual(response.status_code, 404)

    def test_other_methods_are_not_allowed(self):
        urls = (detail_url(self.mine.pk), lines_url(self.mine.pk))
        for url in urls:
            for method in ("post", "put", "patch", "delete"):
                call = getattr(self.admin_client, method)
                response = call(url, {}, format="json")
                self.assertEqual(response.status_code, 405)

    def test_store_owner_gets_403(self):
        for url in (detail_url(self.mine.pk), lines_url(self.mine.pk)):
            response = self.get(url, client=self.client)
            self.assertEqual(response.status_code, 403)

    def test_plain_user_gets_403(self):
        client = client_for(make_user())
        for url in (detail_url(self.mine.pk), lines_url(self.mine.pk)):
            response = self.get(url, client=client)
            self.assertEqual(response.status_code, 403)

    def test_unrelated_platform_permission_gets_403_before_404(self):
        other, _ = add_platform_member([UNRELATED])
        client = client_for(other)
        for url in (detail_url(MISSING_ID), lines_url(MISSING_ID)):
            response = self.get(url, client=client)
            self.assertEqual(response.status_code, 403)

    def test_anonymous_is_rejected(self):
        for url in (detail_url(self.mine.pk), lines_url(self.mine.pk)):
            response = self.get(url, client=client_for())
            self.assertIn(response.status_code, UNAUTHENTICATED)