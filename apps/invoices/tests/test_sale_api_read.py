"""Tests of the sale invoice read API: list, filters, detail."""
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices import rules, services
from apps.invoices.tests.sale_api_base import (
    INVOICE_KEYS,
    LINE_KEYS,
    LIST_KEYS,
    MISSING_ID,
    SaleApiBase,
    detail_url,
    list_url,
)
from apps.parties.tests.base import make_party

PAST = "2000-01-01T00:00:00Z"
FUTURE = "2999-01-01T00:00:00Z"


class ReadBase(SaleApiBase):
    def fetch(self, params=None, user=None):
        client = client_for(user or self.viewer)
        return client.get(list_url(self.store.pk), params or {})

    def numbers(self, response):
        return [row["number"] for row in response.data["results"]]

    def make_invoices(self, count):
        return [self.sell_via_api() for _ in range(count)]

    def issue_raw(
        self, kind, store=None, actor=None, warehouse=None, variant=None
    ):
        where = warehouse or self.warehouse
        head = where if kind == rules.KIND_PURCHASE else None
        return services.issue_invoice(
            actor=actor or self.owner,
            kind=kind,
            store=store or self.store,
            warehouse=head,
            lines=[
                {
                    "warehouse": where if head is None else None,
                    "variant": variant or self.variant,
                    "quantity": 1,
                    "unit_price": 1000,
                }
            ],
        )

    def other_store_sale(self):
        return self.issue_raw(
            rules.KIND_SALE,
            store=self.other_store,
            actor=self.other_owner,
            warehouse=self.other_warehouse,
            variant=self.other_variant,
        )


class ListPermissionTests(ReadBase):
    def test_anonymous_is_rejected(self):
        response = client_for().get(list_url(self.store.pk))
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        self.assertEqual(self.fetch(user=self.outsider).status_code, 404)

    def test_member_of_another_store_gets_404(self):
        self.assertEqual(self.fetch(user=self.other_owner).status_code, 404)

    def test_member_without_permissions_gets_403(self):
        self.assertEqual(self.fetch(user=self.no_perms).status_code, 403)

    def test_viewer_can_list(self):
        self.assertEqual(self.fetch(user=self.viewer).status_code, 200)

    def test_seller_can_list(self):
        self.assertEqual(self.fetch(user=self.seller).status_code, 200)


class ListTests(ReadBase):
    def test_empty_list(self):
        response = self.fetch()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_rows_have_no_receipt_and_no_lines(self):
        self.make_invoices(1)
        row = self.fetch().data["results"][0]
        self.assertEqual(set(row), LIST_KEYS)
        self.assertNotIn("receipt", row)
        self.assertNotIn("lines", row)

    def test_newest_comes_first(self):
        self.make_invoices(3)
        self.assertEqual(self.numbers(self.fetch()), [3, 2, 1])

    def test_only_sale_invoices_of_this_store(self):
        self.make_invoices(2)
        self.other_store_sale()
        self.issue_raw(rules.KIND_POS)
        self.issue_raw(rules.KIND_PURCHASE)
        response = self.fetch()
        self.assertEqual(response.data["count"], 2)
        kinds = {row["kind"] for row in response.data["results"]}
        self.assertEqual(kinds, {"sale"})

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
        self.assertEqual(self.numbers(self.fetch({"number": 2})), [2])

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
        self.assertEqual(self.fetch({"issued_from": FUTURE}).data["count"], 0)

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
        customer = make_party(self.store, name="Customer A")
        self.sell_via_api(party_id=customer.pk)
        self.make_invoices(2)
        response = self.fetch({"party_id": customer.pk})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["party_id"], customer.pk
        )

    def test_search_by_customer_name(self):
        customer = make_party(self.store, name="Customer A")
        self.sell_via_api(party_id=customer.pk)
        self.make_invoices(2)
        response = self.fetch({"search": "Customer"})
        self.assertEqual(response.data["count"], 1)

    def test_unknown_filter_is_rejected(self):
        response = self.fetch({"foo": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", details(response))


class DetailPermissionTests(ReadBase):
    def setUp(self):
        super().setUp()
        self.invoice_id = self.sell_via_api()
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
        self.assertEqual(self.get(self.viewer).status_code, 200)


class DetailTests(ReadBase):
    def get(self, invoice_id, user=None, store=None):
        url = detail_url((store or self.store).pk, invoice_id)
        return client_for(user or self.viewer).get(url)

    def test_detail_output(self):
        invoice_id = self.sell_via_api()
        data = self.get(invoice_id).data
        self.assertEqual(set(data), INVOICE_KEYS)
        self.assertNotIn("receipt", data)
        self.assertEqual(data["id"], invoice_id)
        self.assertEqual(data["total"], 200000)
        self.assertEqual(len(data["lines"]), 1)
        self.assertEqual(set(data["lines"][0]), LINE_KEYS)

    def test_missing_invoice_gives_404(self):
        self.assertEqual(self.get(MISSING_ID).status_code, 404)

    def test_invoice_of_another_store_gives_404(self):
        foreign = self.other_store_sale()
        self.assertEqual(self.get(foreign.pk).status_code, 404)

    def test_own_invoice_through_another_store_gives_404(self):
        invoice_id = self.sell_via_api()
        response = self.get(
            invoice_id, user=self.other_owner, store=self.other_store
        )
        self.assertEqual(response.status_code, 404)

    def test_pos_invoice_gives_404(self):
        pos = self.issue_raw(rules.KIND_POS)
        self.assertEqual(self.get(pos.pk).status_code, 404)

    def test_purchase_invoice_gives_404(self):
        purchase = self.issue_raw(rules.KIND_PURCHASE)
        self.assertEqual(self.get(purchase.pk).status_code, 404)

    def call(self, method):
        invoice_id = self.sell_via_api()
        client = client_for(self.seller)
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