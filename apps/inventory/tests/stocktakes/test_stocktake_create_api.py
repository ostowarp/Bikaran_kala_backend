"""Seller API of stocktakes: start a count (POST on the list)."""

from decimal import Decimal

from apps.access.factories import add_member, make_store
from apps.inventory.models import Stocktake
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stock.base import (
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

MANAGE = "inventory.stocktake.manage"
VIEW = "inventory.stocktake.view"
UNRELATED = "inventory.transfer.view"


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/stocktakes/"


def detail_url(store_id, stocktake_id):
    return f"{list_url(store_id)}{stocktake_id}/"


class CreateApiBase(StocktakeFlowBase):
    """The store warehouse holds 10 of self.variant and 4 of self.second."""

    def setUp(self):
        super().setUp()
        self.stock(self.wh, "10")
        self.second = self.extra_variant()
        self.stock(self.wh, "4", self.second)

    def post(self, body, client=None, store=None):
        url = list_url((store or self.store).pk)
        return (client or self.client).post(url, body, format="json")

    def body(self, kind="full", warehouse=None, **extra):
        data = {"warehouse_id": (warehouse or self.wh).pk, "kind": kind}
        data.update(extra)
        return data

    def lines_of(self, *variants):
        return [{"variant_id": variant.pk} for variant in variants]

    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400)
        self.assertIn(field, details(response))
        self.assertEqual(Stocktake.objects.count(), 0)

    def other_store_variant(self):
        """A store that is not mine, and a variant that only it sells."""
        other_owner, other_store = make_store()
        variant = make_stock_variant()
        make_store_product(other_store, variant, other_owner)
        return other_store, variant


class StocktakeCreateTests(CreateApiBase):
    def test_full_stocktake_is_started(self):
        response = self.post(self.body())
        self.assertEqual(response.status_code, 201)
        stocktake = Stocktake.objects.get()
        self.assertEqual(response.data["id"], stocktake.pk)
        self.assertEqual(response.data["status"], "counting")
        self.assertEqual(response.data["kind"], "full")
        self.assertEqual(response.data["line_count"], 2)
        self.assertEqual(response.data["counted_count"], 0)
        self.assertEqual(response.data["discrepancy_count"], 0)
        self.assertEqual(response.data["created_by_id"], self.owner.pk)
        self.assertEqual(stocktake.warehouse, self.wh)
        self.assertEqual(stocktake.created_by, self.owner)

    def test_full_stocktake_snapshots_the_stock(self):
        self.assertEqual(self.post(self.body()).status_code, 201)
        stocktake = Stocktake.objects.get()
        first = self.line(stocktake)
        second = self.line(stocktake, self.second)
        self.assertEqual(first.expected_quantity, Decimal("10"))
        self.assertEqual(second.expected_quantity, Decimal("4"))
        self.assertIsNone(first.counted_quantity)
        self.assertIsNone(second.counted_quantity)

    def test_partial_stocktake_counts_only_chosen_variants(self):
        body = self.body("partial", lines=self.lines_of(self.second))
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        stocktake = Stocktake.objects.get()
        self.assertEqual(response.data["kind"], "partial")
        self.assertEqual(response.data["line_count"], 1)
        self.assertEqual(stocktake.lines.count(), 1)
        line = self.line(stocktake, self.second)
        self.assertEqual(line.expected_quantity, Decimal("4"))

    def test_partial_line_without_a_stock_row_expects_zero(self):
        third = self.extra_variant()
        body = self.body("partial", lines=self.lines_of(third))
        self.assertEqual(self.post(body).status_code, 201)
        stocktake = Stocktake.objects.get()
        self.assertEqual(
            self.line(stocktake, third).expected_quantity, Decimal("0")
        )

    def test_note_is_saved(self):
        response = self.post(self.body(note="شمارش قفسه سه"))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Stocktake.objects.get().note, "شمارش قفسه سه")

    def test_response_is_the_detail_of_the_new_stocktake(self):
        response = self.post(self.body())
        self.assertEqual(response.status_code, 201)
        url = detail_url(self.store.pk, response.data["id"])
        again = self.client.get(url)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.data, response.data)

    def test_open_stocktake_of_another_warehouse_does_not_block(self):
        other = make_warehouse(self.store, "Second")
        self.stock(other, "1")
        self.assertEqual(self.post(self.body()).status_code, 201)
        self.assertEqual(
            self.post(self.body(warehouse=other)).status_code, 201
        )
        self.assertEqual(Stocktake.objects.count(), 2)

    def test_new_stocktake_is_allowed_after_cancel(self):
        first = self.start()
        services.cancel_stocktake(actor=self.owner, stocktake=first)
        self.assertEqual(self.post(self.body()).status_code, 201)
        self.assertEqual(Stocktake.objects.count(), 2)


class StocktakeCreateValidationTests(CreateApiBase):
    def test_full_with_lines_gets_400(self):
        body = self.body("full", lines=self.lines_of(self.variant))
        self.assert_rejected(self.post(body), "lines")

    def test_partial_without_lines_gets_400(self):
        self.assert_rejected(self.post(self.body("partial")), "lines")

    def test_partial_with_empty_lines_gets_400(self):
        body = self.body("partial", lines=[])
        self.assert_rejected(self.post(body), "lines")

    def test_partial_over_the_limit_gets_400(self):
        lines = self.lines_of(self.variant) * 501
        body = self.body("partial", lines=lines)
        self.assert_rejected(self.post(body), "lines")

    def test_duplicate_variant_gets_400(self):
        lines = self.lines_of(self.variant, self.variant)
        body = self.body("partial", lines=lines)
        self.assert_rejected(self.post(body), "lines")

    def test_unknown_variant_gets_400(self):
        body = self.body("partial", lines=[{"variant_id": 99999999}])
        self.assert_rejected(self.post(body), "lines")

    def test_variant_of_another_store_gets_400(self):
        _, variant = self.other_store_variant()
        body = self.body("partial", lines=self.lines_of(variant))
        self.assert_rejected(self.post(body), "lines")

    def test_full_of_an_empty_warehouse_gets_400(self):
        empty = make_warehouse(self.store, "Empty")
        response = self.post(self.body(warehouse=empty))
        self.assert_rejected(response, "lines")

    def test_warehouse_that_is_not_mine_gets_400(self):
        other_store, _ = self.other_store_variant()
        theirs = make_warehouse(other_store, "Theirs")
        for warehouse in (theirs, self.central):
            with self.subTest(warehouse=warehouse.name):
                response = self.post(self.body(warehouse=warehouse))
                self.assert_rejected(response, "warehouse_id")

    def test_bad_warehouse_id_gets_400(self):
        for value in (0, -1, "abc", None, 10 ** 12):
            with self.subTest(value=value):
                response = self.post({"warehouse_id": value, "kind": "full"})
                self.assert_rejected(response, "warehouse_id")

    def test_missing_warehouse_id_and_kind_get_400(self):
        response = self.post({})
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertIn("kind", details(response))

    def test_bad_kind_gets_400(self):
        for value in ("weekly", "FULL", "", None, 1):
            with self.subTest(value=value):
                response = self.post(
                    {"warehouse_id": self.wh.pk, "kind": value}
                )
                self.assert_rejected(response, "kind")

    def test_bad_lines_shape_gets_400(self):
        shapes = ("abc", 5, None, [1], [{}], [{"variant_id": "x"}],
                  [{"variant_id": None}])
        for lines in shapes:
            with self.subTest(lines=lines):
                body = self.body("partial", lines=lines)
                self.assert_rejected(self.post(body), "lines")

    def test_bad_note_gets_400(self):
        for note in (None, ["a"], {"a": 1}, "x" * 201):
            with self.subTest(note=note):
                body = self.body(note=note)
                self.assert_rejected(self.post(body), "note")

    def test_unknown_fields_get_400(self):
        extras = ({"foo": 1}, {"status": "applied"}, {"created_by_id": 1})
        for extra in extras:
            with self.subTest(extra=extra):
                response = self.post(self.body(**extra))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(Stocktake.objects.count(), 0)

    def test_unknown_field_in_a_line_gets_400(self):
        line = {"variant_id": self.variant.pk, "owner": 1}
        body = self.body("partial", lines=[line])
        self.assert_rejected(self.post(body), "lines")

    def test_second_open_stocktake_of_the_same_warehouse_gets_400(self):
        self.assertEqual(self.post(self.body()).status_code, 201)
        response = self.post(self.body())
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertEqual(Stocktake.objects.count(), 1)


class StocktakeCreateSecurityTests(CreateApiBase):
    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        response = self.post(self.body(), client=client_for(stranger))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_member_without_manage_permission_gets_403(self):
        for code in (VIEW, UNRELATED):
            with self.subTest(code=code):
                user, _ = add_member(self.store, [code])
                response = self.post(self.body(), client=client_for(user))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(Stocktake.objects.count(), 0)

    def test_member_with_manage_permission_can_start(self):
        user, _ = add_member(self.store, [MANAGE])
        response = self.post(self.body(), client=client_for(user))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["created_by_id"], user.pk)
        self.assertEqual(Stocktake.objects.get().created_by, user)

    def test_permission_is_checked_before_the_body(self):
        user, _ = add_member(self.store, [VIEW])
        stranger, _ = make_store()
        member_response = self.post({}, client=client_for(user))
        stranger_response = self.post({}, client=client_for(stranger))
        self.assertEqual(member_response.status_code, 403)
        self.assertEqual(stranger_response.status_code, 404)

    def test_unauthenticated_user_is_rejected(self):
        response = self.post(self.body(), client=client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_multipart_gets_415(self):
        response = self.client.post(
            list_url(self.store.pk), self.body(), format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assertEqual(Stocktake.objects.count(), 0)