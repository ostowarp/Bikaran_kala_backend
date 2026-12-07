"""Platform admin API of stocktakes: write counted quantities (PUT counts)."""

from decimal import Decimal

from apps.access.factories import add_platform_member, make_store
from apps.catalog.factories import make_unit
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StocktakeLine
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

ADJUST = "platform.inventory.stock.adjust"
VIEW = "platform.inventory.stock.view"
COUNTED_ACTION = "stocktake.counted"
MISSING_ID = 99999999


def stocktake_url(stocktake_id):
    return f"/api/v1/admin/stocktakes/{stocktake_id}/"


def counts_url(stocktake_id):
    return f"{stocktake_url(stocktake_id)}counts/"


class AdminCountApiBase(StocktakeFlowBase):
    """Seller warehouse: 10 of self.variant and 4 of self.second, one open
    count. Central warehouse: 5 platform units, one open count."""

    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([ADJUST, VIEW])
        self.admin_client = client_for(self.staff)
        self.stock(self.wh, "10")
        self.second = self.extra_variant()
        self.stock(self.wh, "4", self.second)
        self.stocktake = self.start()
        self.first_line = self.line(self.stocktake)
        self.second_line = self.line(self.stocktake, self.second)
        self.platform_stock(self.central, "5")
        self.central_stocktake = services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full"
        )
        self.central_line = self.central_stocktake.lines.get()

    def put(self, body, client=None, stocktake_id=None):
        url = counts_url(stocktake_id or self.stocktake.pk)
        return (client or self.admin_client).put(url, body, format="json")

    def entry(self, line, quantity, **extra):
        data = {"line_id": line.pk, "counted_quantity": quantity}
        data.update(extra)
        return data

    def body(self, *entries):
        return {"counts": list(entries)}

    def saved(self, line):
        return StocktakeLine.objects.get(pk=line.pk)

    def assert_nothing_counted(self):
        counted = StocktakeLine.objects.filter(
            counted_quantity__isnull=False
        ).count()
        self.assertEqual(counted, 0)

    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400)
        self.assertIn(field, details(response))
        self.assert_nothing_counted()

    def other_store_line(self):
        """A count of another store, and its only line."""
        other_owner, other_store = make_store()
        variant = make_stock_variant()
        make_store_product(other_store, variant, other_owner)
        warehouse = make_warehouse(other_store, "Theirs")
        make_stock_item(warehouse, variant, owner=other_store, quantity="3")
        stocktake = services.start_stocktake(
            actor=other_owner, warehouse=warehouse, kind="full"
        )
        return stocktake, stocktake.lines.get()

    def count_all_and_submit(self):
        self.count(
            self.stocktake,
            (self.first_line, "10"),
            (self.second_line, "4"),
        )
        services.submit_stocktake(actor=self.owner, stocktake=self.stocktake)


class AdminStocktakeCountTests(AdminCountApiBase):
    def test_counts_one_line_of_a_seller_warehouse(self):
        response = self.put(self.body(self.entry(self.first_line, "8")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.stocktake.pk)
        self.assertEqual(response.data["status"], "counting")
        self.assertEqual(response.data["line_count"], 2)
        self.assertEqual(response.data["counted_count"], 1)
        self.assertEqual(response.data["discrepancy_count"], 1)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("8")
        )
        self.assertIsNone(self.saved(self.second_line).counted_quantity)

    def test_counts_several_lines(self):
        response = self.put(
            self.body(
                self.entry(self.first_line, "8"),
                self.entry(self.second_line, "4"),
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["counted_count"], 2)
        self.assertEqual(response.data["discrepancy_count"], 1)
        self.assertEqual(
            self.saved(self.second_line).counted_quantity, Decimal("4")
        )

    def test_counts_a_line_of_the_central_warehouse(self):
        response = self.put(
            self.body(self.entry(self.central_line, "3")),
            stocktake_id=self.central_stocktake.pk,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.central_stocktake.pk)
        self.assertEqual(response.data["line_count"], 1)
        self.assertEqual(response.data["counted_count"], 1)
        self.assertEqual(response.data["discrepancy_count"], 1)
        self.assertEqual(
            self.saved(self.central_line).counted_quantity, Decimal("3")
        )
        self.assert_nothing_counted_in(self.stocktake)

    def assert_nothing_counted_in(self, stocktake):
        counted = stocktake.lines.filter(
            counted_quantity__isnull=False
        ).count()
        self.assertEqual(counted, 0)

    def test_json_number_and_text_both_work(self):
        response = self.put(
            self.body(
                self.entry(self.first_line, 10),
                self.entry(self.second_line, "4"),
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["counted_count"], 2)
        self.assertEqual(response.data["discrepancy_count"], 0)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("10")
        )

    def test_zero_is_a_real_count(self):
        response = self.put(self.body(self.entry(self.first_line, 0)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["counted_count"], 1)
        self.assertEqual(response.data["discrepancy_count"], 1)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("0")
        )

    def test_recount_replaces_the_value(self):
        self.put(self.body(self.entry(self.first_line, "8")))
        response = self.put(self.body(self.entry(self.first_line, "9")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["counted_count"], 1)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("9")
        )

    def test_decimal_quantity_for_a_decimal_unit(self):
        unit = make_unit(allows_decimal=True)
        variant = make_stock_variant(unit=unit)
        make_store_product(self.store, variant, self.owner)
        self.stock(self.wh, "3", variant)
        services.cancel_stocktake(actor=self.owner, stocktake=self.stocktake)
        stocktake = self.start()
        line = self.line(stocktake, variant)
        response = self.put(
            self.body(self.entry(line, "2.5")), stocktake_id=stocktake.pk
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.saved(line).counted_quantity, Decimal("2.5"))

    def test_note_is_saved(self):
        entry = self.entry(self.first_line, "8", note="دو بسته خراب")
        self.assertEqual(self.put(self.body(entry)).status_code, 200)
        self.assertEqual(self.saved(self.first_line).note, "دو بسته خراب")

    def test_missing_note_keeps_the_old_note(self):
        entry = self.entry(self.first_line, "8", note="دو بسته خراب")
        self.put(self.body(entry))
        response = self.put(self.body(self.entry(self.first_line, "9")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.saved(self.first_line).note, "دو بسته خراب")

    def test_empty_note_clears_the_note(self):
        entry = self.entry(self.first_line, "8", note="دو بسته خراب")
        self.put(self.body(entry))
        entry = self.entry(self.first_line, "8", note="")
        self.assertEqual(self.put(self.body(entry)).status_code, 200)
        self.assertEqual(self.saved(self.first_line).note, "")

    def test_response_is_the_detail_of_the_stocktake(self):
        response = self.put(self.body(self.entry(self.first_line, "8")))
        self.assertEqual(response.status_code, 200)
        again = self.admin_client.get(stocktake_url(self.stocktake.pk))
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.data, response.data)

    def test_counted_lines_leave_the_uncounted_filter(self):
        self.put(self.body(self.entry(self.first_line, "8")))
        url = f"{stocktake_url(self.stocktake.pk)}lines/"
        response = self.admin_client.get(url, {"only_uncounted": "true"})
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.data["results"]]
        self.assertEqual(ids, [self.second_line.pk])

    def test_a_log_entry_is_written_only_for_a_good_call(self):
        logs = AuditLog.objects.filter(action=COUNTED_ACTION)
        self.assertEqual(logs.count(), 0)
        self.put(self.body(self.entry(self.first_line, "-1")))
        self.assertEqual(logs.count(), 0)
        self.put(self.body(self.entry(self.first_line, "8")))
        self.assertEqual(logs.count(), 1)

    def test_log_of_a_seller_warehouse_has_the_staff_and_the_store(self):
        self.put(self.body(self.entry(self.first_line, "8")))
        log = AuditLog.objects.get(action=COUNTED_ACTION)
        self.assertEqual(log.actor_id, self.staff.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["stocktake_id"], self.stocktake.pk)

    def test_log_of_the_central_warehouse_has_the_staff_and_no_store(self):
        self.put(
            self.body(self.entry(self.central_line, "5")),
            stocktake_id=self.central_stocktake.pk,
        )
        log = AuditLog.objects.get(action=COUNTED_ACTION)
        self.assertEqual(log.actor_id, self.staff.pk)
        self.assertIsNone(log.store_id)
        self.assertEqual(
            log.metadata["stocktake_id"], self.central_stocktake.pk
        )

    def test_counting_does_not_change_the_stock(self):
        self.put(self.body(self.entry(self.first_line, "8")))
        item = StockItem.objects.get(warehouse=self.wh, variant=self.variant)
        self.assertEqual(item.quantity, Decimal("10"))
        self.assertEqual(self.moves(self.stocktake), [])


class AdminCountValidationTests(AdminCountApiBase):
    def test_quantities_that_break_a_rule_get_400_on_lines(self):
        for value in ("-1", "abc", "1.2345", "NaN", "1_0"):
            with self.subTest(value=value):
                response = self.put(
                    self.body(self.entry(self.first_line, value))
                )
                self.assert_rejected(response, "lines")

    def test_quantities_of_a_wrong_shape_get_400_on_counts(self):
        values = ("", None, True, False, [], {}, "9" * 31)
        for value in values:
            with self.subTest(value=value):
                response = self.put(
                    self.body(self.entry(self.first_line, value))
                )
                self.assert_rejected(response, "counts")
        missing = {"line_id": self.first_line.pk}
        self.assert_rejected(self.put(self.body(missing)), "counts")

    def test_fraction_for_an_integer_unit_gets_400(self):
        response = self.put(self.body(self.entry(self.first_line, "2.5")))
        self.assert_rejected(response, "lines")

    def test_one_bad_line_saves_nothing(self):
        response = self.put(
            self.body(
                self.entry(self.first_line, "8"),
                self.entry(self.second_line, "-1"),
            )
        )
        self.assert_rejected(response, "lines")

    def test_duplicate_line_gets_400(self):
        response = self.put(
            self.body(
                self.entry(self.first_line, "8"),
                self.entry(self.first_line, "9"),
            )
        )
        self.assert_rejected(response, "lines")

    def test_lines_of_other_counts_get_400(self):
        _, theirs = self.other_store_line()
        cases = {
            "another store": theirs.pk,
            "central count": self.central_line.pk,
            "missing": MISSING_ID,
        }
        for name, line_id in cases.items():
            with self.subTest(case=name):
                entry = {"line_id": line_id, "counted_quantity": "1"}
                response = self.put(self.body(entry))
                self.assert_rejected(response, "lines")

    def test_bad_line_id_gets_400(self):
        for value in (0, -1, "abc", None, 10 ** 12):
            with self.subTest(value=value):
                entry = {"line_id": value, "counted_quantity": "1"}
                response = self.put(self.body(entry))
                self.assert_rejected(response, "counts")
        response = self.put(self.body({"counted_quantity": "1"}))
        self.assert_rejected(response, "counts")

    def test_bad_counts_list_gets_400(self):
        bodies = (
            {},
            {"counts": []},
            {"counts": None},
            {"counts": "abc"},
            {"counts": 5},
            {"counts": [1]},
            {"counts": ["x"]},
        )
        for body in bodies:
            with self.subTest(body=body):
                self.assert_rejected(self.put(body), "counts")

    def test_more_than_500_counts_get_400(self):
        entries = [self.entry(self.first_line, "1")] * 501
        self.assert_rejected(self.put(self.body(*entries)), "counts")

    def test_bad_note_gets_400(self):
        for note in (None, ["a"], {"a": 1}, "x" * 201):
            with self.subTest(note=note):
                entry = self.entry(self.first_line, "8", note=note)
                self.assert_rejected(self.put(self.body(entry)), "counts")

    def test_unknown_fields_get_400(self):
        line = self.first_line
        bodies = (
            {"counts": [self.entry(line, "8")], "foo": 1},
            {"counts": [self.entry(line, "8", owner=1)]},
            {"counts": [self.entry(line, "8", expected_quantity="1")]},
        )
        for index, body in enumerate(bodies):
            with self.subTest(case=index):
                response = self.put(body)
                self.assertEqual(response.status_code, 400)
                self.assert_nothing_counted()

    def assert_status_error(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", details(response))

    def test_submitted_stocktake_cannot_be_recounted(self):
        self.count_all_and_submit()
        response = self.put(self.body(self.entry(self.first_line, "1")))
        self.assert_status_error(response)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("10")
        )

    def test_applied_stocktake_cannot_be_recounted(self):
        self.count_all_and_submit()
        services.apply_stocktake(actor=self.owner, stocktake=self.stocktake)
        response = self.put(self.body(self.entry(self.first_line, "1")))
        self.assert_status_error(response)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("10")
        )

    def test_rejected_stocktake_cannot_be_recounted(self):
        self.count_all_and_submit()
        services.reject_stocktake(
            actor=self.owner,
            stocktake=self.stocktake,
            reason="شمارش اشتباه بود",
        )
        response = self.put(self.body(self.entry(self.first_line, "1")))
        self.assert_status_error(response)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("10")
        )

    def test_cancelled_stocktake_cannot_be_counted(self):
        services.cancel_stocktake(actor=self.owner, stocktake=self.stocktake)
        response = self.put(self.body(self.entry(self.first_line, "1")))
        self.assert_status_error(response)
        self.assert_nothing_counted()


class AdminCountSecurityTests(AdminCountApiBase):
    def test_staff_with_view_permission_only_gets_403(self):
        viewer, _ = add_platform_member([VIEW])
        body = self.body(self.entry(self.first_line, "8"))
        response = self.put(body, client=client_for(viewer))
        self.assertEqual(response.status_code, 403)
        self.assert_nothing_counted()

    def test_store_owner_gets_403(self):
        body = self.body(self.entry(self.first_line, "8"))
        response = self.put(body, client=self.client)
        self.assertEqual(response.status_code, 403)
        self.assert_nothing_counted()

    def test_plain_user_gets_403(self):
        body = self.body(self.entry(self.first_line, "8"))
        response = self.put(body, client=client_for(self.admin))
        self.assertEqual(response.status_code, 403)
        self.assert_nothing_counted()

    def test_staff_with_adjust_permission_alone_can_count(self):
        staff, _ = add_platform_member([ADJUST])
        body = self.body(self.entry(self.first_line, "8"))
        response = self.put(body, client=client_for(staff))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.saved(self.first_line).counted_quantity, Decimal("8")
        )

    def test_permission_comes_before_stocktake_and_body(self):
        viewer, _ = add_platform_member([VIEW])
        denied = self.put({}, client=client_for(viewer))
        missing = self.put({}, stocktake_id=MISSING_ID)
        empty = self.put({})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(empty.status_code, 400)

    def test_denied_user_gets_403_even_for_a_missing_stocktake(self):
        viewer, _ = add_platform_member([VIEW])
        response = self.put(
            {}, client=client_for(viewer), stocktake_id=MISSING_ID
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_user_is_rejected(self):
        body = self.body(self.entry(self.first_line, "8"))
        response = self.put(body, client=client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assert_nothing_counted()

    def test_wrong_methods_get_405(self):
        url = counts_url(self.stocktake.pk)
        for method in ("get", "post", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.admin_client, method)(url)
                self.assertEqual(response.status_code, 405)
        self.assert_nothing_counted()

    def test_multipart_gets_415(self):
        url = counts_url(self.stocktake.pk)
        response = self.admin_client.put(
            url, {"counts": "x"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_nothing_counted()