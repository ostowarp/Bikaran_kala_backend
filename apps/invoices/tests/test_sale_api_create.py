"""Tests of the sale invoice create API (POST)."""
from decimal import Decimal

from apps.core.models import AuditLog
from apps.inventory.models import StockMovement
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices.models import Invoice
from apps.invoices.sales.services import REFERENCE_TYPE
from apps.invoices.tests.sale_api_base import (
    INVOICE_KEYS,
    LINE_KEYS,
    SaleApiBase,
    list_url,
)
from apps.invoices.tests.sale_create_base import ROW_WORD
from apps.parties.tests.base import make_party


class CreatePermissionTests(SaleApiBase):
    def test_anonymous_is_rejected(self):
        response = client_for().post(
            list_url(self.store.pk), self.payload(), format="json"
        )
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        self.assertEqual(self.create(self.outsider).status_code, 404)

    def test_member_of_another_store_gets_404(self):
        self.assertEqual(self.create(self.other_owner).status_code, 404)

    def test_member_without_permissions_gets_403(self):
        self.assertEqual(self.create(self.no_perms).status_code, 403)

    def test_viewer_cannot_create(self):
        self.assertEqual(self.create(self.viewer).status_code, 403)

    def test_seller_can_create(self):
        response = self.create(self.seller)
        self.assertEqual(response.status_code, 201, response.data)

    def test_owner_can_create(self):
        response = self.create(self.owner)
        self.assertEqual(response.status_code, 201, response.data)

    def test_denied_requests_create_nothing(self):
        self.create(self.viewer)
        self.create(self.outsider)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))


class CreateMethodTests(SaleApiBase):
    def call(self, method):
        client = client_for(self.seller)
        return getattr(client, method)(
            list_url(self.store.pk), self.payload(), format="json"
        )

    def test_put_is_not_allowed(self):
        self.assertEqual(self.call("put").status_code, 405)

    def test_patch_is_not_allowed(self):
        self.assertEqual(self.call("patch").status_code, 405)

    def test_delete_is_not_allowed(self):
        self.assertEqual(self.call("delete").status_code, 405)

    def test_multipart_is_not_supported(self):
        response = client_for(self.seller).post(
            list_url(self.store.pk),
            {"warehouse_id": self.warehouse.pk},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class CreateResultTests(SaleApiBase):
    def test_invoice_output(self):
        data = self.create().data
        self.assertEqual(set(data), INVOICE_KEYS)
        self.assertEqual(data["kind"], "sale")
        self.assertEqual(data["status"], "issued")
        self.assertIsNone(data["warehouse_id"])
        self.assertIsNone(data["party_id"])
        self.assertEqual(data["subtotal"], 200000)
        self.assertEqual(data["discount_total"], 0)

    def test_line_output(self):
        lines = self.create().data["lines"]
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertEqual(line["position"], 1)
        self.assertEqual(line["variant_id"], self.variant.pk)
        self.assertEqual(line["quantity"], "2.000")
        self.assertEqual(line["unit_price"], 100000)
        self.assertEqual(line["line_total"], 200000)
        self.assertEqual(line["warehouse_id"], self.warehouse.pk)
        self.assertEqual(line["warehouse_name"], self.warehouse.name)

    def test_sale_takes_stock_and_writes_movement(self):
        invoice_id = self.create().data["id"]
        self.assertEqual(self.stock_of(self.variant), Decimal("98"))
        move = StockMovement.objects.get(kind="sale_out")
        self.assertEqual(move.change, Decimal("-2"))
        self.assertEqual(move.reference_type, REFERENCE_TYPE)
        self.assertEqual(move.reference_id, str(invoice_id))

    def test_numbers_follow_each_other(self):
        first = self.create().data["number"]
        second = self.create().data["number"]
        self.assertEqual(second, first + 1)

    def test_customer_is_frozen_on_the_invoice(self):
        customer = make_party(self.store, name="Ali")
        body = self.payload(party_id=customer.pk)
        data = self.create(body=body).data
        self.assertEqual(data["party_id"], customer.pk)
        self.assertEqual(data["counterparty_name"], "Ali")

    def test_null_party_is_accepted(self):
        response = self.create(body=self.payload(party_id=None))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["party_id"])

    def test_note_is_saved(self):
        data = self.create(body=self.payload(note="Counter sale 5")).data
        self.assertEqual(data["note"], "Counter sale 5")

    def test_invoice_is_saved_for_the_store(self):
        invoice = Invoice.objects.get(pk=self.create().data["id"])
        self.assertEqual(invoice.store_id, self.store.pk)
        self.assertEqual(invoice.kind, "sale")
        self.assertEqual(invoice.created_by, self.seller)
        self.assertEqual(invoice.lines.count(), 1)

    def test_audit_log_is_written(self):
        self.create()
        logs = AuditLog.objects.filter(action="invoice.issued")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs[0].store_id, self.store.pk)
        self.assertEqual(logs[0].actor, self.seller)


class CreateShortageTests(SaleApiBase):
    def test_short_line_gives_400_on_lines(self):
        body = self.payload([self.api_line(quantity="101")])
        response = self.create(body=body)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("lines", details(response))
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))
        self.assert_nothing_sold()

    def test_short_row_is_named_by_its_number(self):
        short = self.make_sellable(stock="1")
        rows = [self.api_line(), self.api_line(short, "5")]
        response = self.create(body=self.payload(rows))
        self.assertEqual(response.status_code, 400, response.data)
        first = str(details(response)["lines"][0])
        self.assertTrue(first.startswith(ROW_WORD + " 2"), first)

    def test_two_rows_of_one_variant_are_summed(self):
        rows = [self.api_line(quantity="60"), self.api_line(quantity="60")]
        response = self.create(body=self.payload(rows))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))
        self.assert_nothing_sold()