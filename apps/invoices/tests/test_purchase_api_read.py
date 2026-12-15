"""Tests of the purchase invoice read API: list, filters, detail."""
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices import rules, services
from apps.invoices.tests.purchase_api_base import (
    PurchaseApiBase,
    detail_url,
    list_url,
    receive_url,
)
from apps.invoices.tests.test_purchase_api_create import (
    INVOICE_KEYS,
    LINE_KEYS,
)

LIST_KEYS = INVOICE_KEYS - {"lines"}
RECEIPT_KEYS = {"received_at", "received_by_id"}
PAST = "2000-01-01T00:00:00Z"
FUTURE = "2999-01-01T00:00:00Z"
MISSING_ID = 999999999


class ReadBase(PurchaseApiBase):
    def fetch(self, params=None, user=None):
        client = client_for(user or self.viewer_only)
        return client.get(list_url(self.store.pk), params or {})

    def numbers(self, response):
        return [row["number"] for row in response.data["results"]]

    def make_invoices(self, count):
        return [self.purchase_via_api() for _ in range(count)]

    def receive(self, invoice_id, user=None):
        return client_for(user or self.keeper).post(
            receive_url(self.store.pk, invoice_id), {}, format="json"
        )

    def other_store_invoice(self):
        return services.issue_invoice(
            actor=self.other_owner,
            kind=rules.KIND_PURCHASE,
            store=self.other_store,
            warehouse=self.other_warehouse,
            lines=[
                {
                    "variant": self.other_variant,
                    "quantity": 1,
                    "unit_price": 1000,
                }
            ],
        )

    def sale_invoice(self):
        return services.issue_invoice(
            actor=self.owner,
            kind=rules.KIND_SALE,
            store=self.store,
            lines=[
                {
                    "warehouse": self.warehouse,
                    "variant": self.variant,
                    "quantity": 1,
                    "unit_price": 1000,
                }
            ],
        )


class ListPermissionTests(ReadBase):
    def test_anonymous_is_rejected(self):
        response = client_for().get(list_url(self.store.pk))
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        self.assertEqual(self.fetch(user=self.outsider).status_code, 404)

    def test_member_of_another_store_gets_404(self):
        response = self.fetch(user=self.other_owner)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permissions_gets_403(self):
        self.assertEqual(self.fetch(user=self.no_perms).status_code, 403)

    def test_viewer_can_list(self):
        self.assertEqual(self.fetch(user=self.viewer_only).status_code, 200)

    def test_warehouse_keeper_can_list(self):
        self.assertEqual(self.fetch(user=self.keeper).status_code, 200)

    def test_buyer_can_list(self):
        self.assertEqual(self.fetch(user=self.buyer).status_code, 200)


class ListTests(ReadBase):
    def test_empty_list(self):
        response = self.fetch()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_rows_have_receipt_but_no_lines(self):
        self.make_invoices(1)
        row = self.fetch().data["results"][0]
        self.assertEqual(set(row), LIST_KEYS)
        self.assertIsNone(row["receipt"])

    def test_newest_comes_first(self):
        self.make_invoices(3)
        self.assertEqual(self.numbers(self.fetch()), [3, 2, 1])

    def test_only_purchase_invoices_of_this_store(self):
        self.make_invoices(2)
        self.other_store_invoice()
        self.sale_invoice()
        response = self.fetch()
        self.assertEqual(response.data["count"], 2)
        kinds = {row["kind"] for row in response.data["results"]}
        self.assertEqual(kinds, {"purchase"})

    def test_receipt_is_shown_after_receive(self):
        first, second = self.make_invoices(2)
        self.assertEqual(self.receive(first).status_code, 200)
        rows = {row["id"]: row for row in self.fetch().data["results"]}
        self.assertEqual(set(rows[first]["receipt"]), RECEIPT_KEYS)
        self.assertEqual(
            rows[first]["receipt"]["received_by_id"], self.keeper.pk
        )
        self.assertIsNone(rows[second]["receipt"])

    def test_page_size_and_next_page(self):
        self.make_invoices(3)
        response = self.fetch({"page_size": 2})
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertIsNotNone(response.data["next"])
        second = self.fetch({"page_size": 2, "page": 2})
        self.assertEqual(len(second.data["results"]), 1)
        self.assertIsNone(second.data["next"])


class FilterTests(ReadBase):
    def test_number_filter(self):
        self.make_invoices(3)
        response = self.fetch({"number": 2})
        self.assertEqual(self.numbers(response), [2])

    def test_number_zero_is_rejected(self):
        response = self.fetch({"number": 0})
        self.assertEqual(response.status_code, 400)
        self.assertIn("number", details(response))

    def test_status_issued_filter(self):
        self.make_invoices(2)
        self.assertEqual(self.fetch({"status": "issued"}).data["count"], 2)

    def test_status_void_filter_gives_nothing(self):
        self.make_invoices(2)
        self.assertEqual(self.fetch({"status": "void"}).data["count"], 0)

    def test_unknown_status_is_rejected(self):
        response = self.fetch({"status": "paid"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", details(response))

    def test_issued_from_in_the_future_gives_nothing(self):
        self.make_invoices(2)
        response = self.fetch({"issued_from": FUTURE})
        self.assertEqual(response.data["count"], 0)

    def test_issued_from_in_the_past_gives_all(self):
        self.make_invoices(2)
        self.assertEqual(self.fetch({"issued_from": PAST}).data["count"], 2)

    def test_issued_to_in_the_past_gives_nothing(self):
        self.make_invoices(2)
        self.assertEqual(self.fetch({"issued_to": PAST}).data["count"], 0)

    def test_issued_to_in_the_future_gives_all(self):
        self.make_invoices(2)
        self.assertEqual(self.fetch({"issued_to": FUTURE}).data["count"], 2)

    def test_bad_date_is_rejected(self):
        response = self.fetch({"issued_from": "yesterday"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("issued_from", details(response))

    def test_party_filter(self):
        self.create(body=self.body(party_id=self.supplier.pk))
        self.make_invoices(2)
        response = self.fetch({"party_id": self.supplier.pk})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["party_id"], self.supplier.pk
        )

    def test_search_by_supplier_name(self):
        self.create(body=self.body(party_id=self.supplier.pk))
        self.make_invoices(2)
        response = self.fetch({"search": "Supplier"})
        self.assertEqual(response.data["count"], 1)

    def test_unknown_filter_is_rejected(self):
        response = self.fetch({"foo": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", details(response))


class DetailPermissionTests(ReadBase):
    def setUp(self):
        self.invoice_id = self.purchase_via_api()
        self.url = detail_url(self.store.pk, self.invoice_id)

    def get(self, user=None):
        return client_for(user).get(self.url)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get().status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        self.assertEqual(self.get(self.outsider).status_code, 404)

    def test_member_of_another_store_gets_404(self):
        self.assertEqual(self.get(self.other_owner).status_code, 404)

    def test_member_without_permissions_gets_403(self):
        self.assertEqual(self.get(self.no_perms).status_code, 403)

    def test_viewer_can_read(self):
        self.assertEqual(self.get(self.viewer_only).status_code, 200)


class DetailTests(ReadBase):
    def get(self, invoice_id, user=None, store=None):
        url = detail_url((store or self.store).pk, invoice_id)
        return client_for(user or self.viewer_only).get(url)

    def test_detail_output(self):
        invoice_id = self.purchase_via_api()
        data = self.get(invoice_id).data
        self.assertEqual(set(data), INVOICE_KEYS)
        self.assertEqual(data["id"], invoice_id)
        self.assertEqual(data["total"], 300000)
        self.assertIsNone(data["receipt"])
        self.assertEqual(len(data["lines"]), 1)
        self.assertEqual(set(data["lines"][0]), LINE_KEYS)

    def test_detail_shows_receipt_after_receive(self):
        invoice_id = self.purchase_via_api()
        self.receive(invoice_id)
        receipt = self.get(invoice_id).data["receipt"]
        self.assertEqual(set(receipt), RECEIPT_KEYS)

    def test_missing_invoice_gives_404(self):
        self.assertEqual(self.get(MISSING_ID).status_code, 404)

    def test_invoice_of_another_store_gives_404(self):
        foreign = self.other_store_invoice()
        self.assertEqual(self.get(foreign.pk).status_code, 404)

    def test_own_invoice_through_another_store_gives_404(self):
        invoice_id = self.purchase_via_api()
        response = self.get(
            invoice_id, user=self.other_owner, store=self.other_store
        )
        self.assertEqual(response.status_code, 404)

    def test_sale_invoice_gives_404(self):
        sale = self.sale_invoice()
        self.assertEqual(self.get(sale.pk).status_code, 404)

    def call(self, method):
        invoice_id = self.purchase_via_api()
        client = client_for(self.buyer)
        url = detail_url(self.store.pk, invoice_id)
        return getattr(client, method)(url, {}, format="json")

    def test_put_is_not_allowed(self):
        self.assertEqual(self.call("put").status_code, 405)

    def test_patch_is_not_allowed(self):
        self.assertEqual(self.call("patch").status_code, 405)

    def test_delete_is_not_allowed(self):
        self.assertEqual(self.call("delete").status_code, 405)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.call("post").status_code, 405)