"""Tests of the purchase invoice create API (POST)."""
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices.models import Invoice
from apps.invoices.tests.purchase_api_base import PurchaseApiBase, list_url
from apps.parties.tests.base import make_party

MISSING_ID = 999999999
ROW_WORD = "\u0631\u062f\u06cc\u0641"
INVOICE_KEYS = {
    "id",
    "kind",
    "number",
    "status",
    "issued_at",
    "warehouse_id",
    "party_id",
    "issuer_name",
    "counterparty_name",
    "counterparty_phone",
    "subtotal",
    "discount_total",
    "tax_total",
    "total",
    "note",
    "created_at",
    "receipt",
    "lines",
}
LINE_KEYS = {
    "position",
    "variant_id",
    "product_name",
    "variant_name",
    "sku",
    "barcode",
    "unit_name",
    "quantity",
    "unit_price",
    "discount_amount",
    "tax_percent",
    "tax_amount",
    "line_total",
}


class CreateBase(PurchaseApiBase):
    def one_line(self, **extra):
        line = {
            "variant_id": self.variant.pk,
            "quantity": "3",
            "unit_price": 100000,
        }
        line.update(extra)
        return line

    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(field, details(response))
        self.assertEqual(Invoice.objects.count(), 0)


class CreatePermissionTests(CreateBase):
    def test_anonymous_is_rejected(self):
        response = client_for().post(
            list_url(self.store.pk), self.body(), format="json"
        )
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        self.assertEqual(self.create(self.outsider).status_code, 404)

    def test_member_of_another_store_gets_404(self):
        self.assertEqual(self.create(self.other_owner).status_code, 404)

    def test_member_without_permissions_gets_403(self):
        self.assertEqual(self.create(self.no_perms).status_code, 403)

    def test_viewer_cannot_create(self):
        self.assertEqual(self.create(self.viewer_only).status_code, 403)

    def test_warehouse_keeper_cannot_create(self):
        self.assertEqual(self.create(self.keeper).status_code, 403)

    def test_buyer_can_create(self):
        response = self.create(self.buyer)
        self.assertEqual(response.status_code, 201, response.data)

    def test_denied_requests_create_nothing(self):
        self.create(self.keeper)
        self.create(self.outsider)
        self.assertEqual(Invoice.objects.count(), 0)


class CreateMethodTests(CreateBase):
    def call(self, method):
        client = client_for(self.buyer)
        return getattr(client, method)(
            list_url(self.store.pk), self.body(), format="json"
        )

    def test_put_is_not_allowed(self):
        self.assertEqual(self.call("put").status_code, 405)

    def test_patch_is_not_allowed(self):
        self.assertEqual(self.call("patch").status_code, 405)

    def test_delete_is_not_allowed(self):
        self.assertEqual(self.call("delete").status_code, 405)

    def test_multipart_is_not_supported(self):
        response = client_for(self.buyer).post(
            list_url(self.store.pk),
            {"warehouse_id": self.warehouse.pk},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class CreateResultTests(CreateBase):
    def test_invoice_output(self):
        data = self.create().data
        self.assertEqual(set(data), INVOICE_KEYS)
        self.assertEqual(data["kind"], "purchase")
        self.assertEqual(data["status"], "issued")
        self.assertEqual(data["warehouse_id"], self.warehouse.pk)
        self.assertIsNone(data["party_id"])
        self.assertEqual(data["subtotal"], 300000)
        self.assertEqual(data["discount_total"], 0)
        self.assertEqual(data["tax_total"], 0)
        self.assertEqual(data["total"], 300000)
        self.assertIsNone(data["receipt"])

    def test_line_output(self):
        lines = self.create().data["lines"]
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertEqual(line["position"], 1)
        self.assertEqual(line["variant_id"], self.variant.pk)
        self.assertEqual(line["quantity"], "3.000")
        self.assertEqual(line["unit_price"], 100000)
        self.assertEqual(line["line_total"], 300000)

    def test_numbers_follow_each_other(self):
        first = self.create().data["number"]
        second = self.create().data["number"]
        self.assertEqual(second, first + 1)

    def test_supplier_is_frozen_on_the_invoice(self):
        body = self.body(party_id=self.supplier.pk)
        data = self.create(body=body).data
        self.assertEqual(data["party_id"], self.supplier.pk)
        self.assertEqual(data["counterparty_name"], "Supplier A")

    def test_null_party_is_accepted(self):
        response = self.create(body=self.body(party_id=None))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["party_id"])

    def test_note_is_saved(self):
        data = self.create(body=self.body(note="Supplier bill 77")).data
        self.assertEqual(data["note"], "Supplier bill 77")

    def test_discount_is_applied(self):
        line = self.one_line(discount_amount=50000)
        data = self.create(body=self.body(lines=[line])).data
        self.assertEqual(data["subtotal"], 300000)
        self.assertEqual(data["discount_total"], 50000)
        self.assertEqual(data["total"], 250000)

    def test_central_warehouse_is_accepted(self):
        body = self.body(warehouse_id=self.central.pk)
        response = self.create(body=body)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["warehouse_id"], self.central.pk)

    def test_invoice_is_saved_for_the_store(self):
        invoice_id = self.create().data["id"]
        invoice = Invoice.objects.get(pk=invoice_id)
        self.assertEqual(invoice.store_id, self.store.pk)
        self.assertEqual(invoice.kind, "purchase")
        self.assertEqual(invoice.created_by, self.buyer)
        self.assertEqual(invoice.lines.count(), 1)

    def test_nothing_enters_stock(self):
        self.create()
        self.assertEqual(StockItem.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_audit_log_is_written(self):
        self.create()
        logs = AuditLog.objects.filter(action="invoice.issued")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs[0].store_id, self.store.pk)
        self.assertEqual(logs[0].actor, self.buyer)


class CreateInputTests(CreateBase):
    def test_unknown_header_field_is_rejected(self):
        response = self.create(body=self.body(foo=1))
        self.assert_rejected(response, "foo")

    def test_unknown_line_field_is_rejected(self):
        body = self.body(lines=[self.one_line(foo=1)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_issued_at_is_rejected(self):
        body = self.body(issued_at="2026-01-01T10:00:00Z")
        self.assert_rejected(self.create(body=body), "issued_at")

    def test_zero_lines_are_rejected(self):
        response = self.create(body=self.body(lines=[]))
        self.assert_rejected(response, "lines")

    def test_more_than_500_lines_are_rejected(self):
        lines = [self.one_line(quantity=1, unit_price=1)] * 501
        response = self.create(body=self.body(lines=lines))
        self.assert_rejected(response, "lines")

    def test_missing_warehouse_is_rejected(self):
        body = self.body()
        del body["warehouse_id"]
        self.assert_rejected(self.create(body=body), "warehouse_id")

    def test_missing_lines_are_rejected(self):
        body = self.body()
        del body["lines"]
        self.assert_rejected(self.create(body=body), "lines")

    def test_missing_quantity_is_rejected(self):
        line = self.one_line()
        del line["quantity"]
        body = self.body(lines=[line])
        self.assert_rejected(self.create(body=body), "lines")

    def test_boolean_quantity_is_rejected(self):
        body = self.body(lines=[self.one_line(quantity=True)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_text_quantity_is_rejected(self):
        body = self.body(lines=[self.one_line(quantity="abc")])
        self.assert_rejected(self.create(body=body), "lines")

    def test_null_note_is_rejected(self):
        response = self.create(body=self.body(note=None))
        self.assert_rejected(response, "note")

    def test_too_long_note_is_rejected(self):
        response = self.create(body=self.body(note="x" * 1001))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Invoice.objects.count(), 0)


class CreateReferenceTests(CreateBase):
    def test_missing_warehouse_gives_400_on_the_field(self):
        body = self.body(warehouse_id=MISSING_ID)
        self.assert_rejected(self.create(body=body), "warehouse_id")

    def test_warehouse_of_another_store_gives_400(self):
        body = self.body(warehouse_id=self.other_warehouse.pk)
        self.assert_rejected(self.create(body=body), "warehouse_id")

    def test_missing_supplier_gives_400_on_the_field(self):
        body = self.body(party_id=MISSING_ID)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_customer_only_party_gives_400(self):
        body = self.body(party_id=self.other_party.pk)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_supplier_of_another_store_gives_400(self):
        foreign = make_party(self.other_store, "Foreign", is_supplier=True)
        body = self.body(party_id=foreign.pk)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_inactive_supplier_gives_400(self):
        body = self.body(party_id=self.inactive_supplier.pk)
        response = self.create(body=body)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertTrue({"party", "party_id"} & set(details(response)))
        self.assertEqual(Invoice.objects.count(), 0)

    def test_missing_variant_gives_400_on_lines(self):
        body = self.body(lines=[self.one_line(variant_id=MISSING_ID)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_variant_of_another_store_gives_400(self):
        line = self.one_line(variant_id=self.other_variant.pk)
        body = self.body(lines=[line])
        self.assert_rejected(self.create(body=body), "lines")

    def test_bad_row_is_named_by_its_number(self):
        bad = self.one_line(variant_id=MISSING_ID)
        body = self.body(lines=[self.one_line(), bad])
        response = self.create(body=body)
        self.assert_rejected(response, "lines")
        first = str(details(response)["lines"][0])
        self.assertTrue(first.startswith(ROW_WORD + " 2"), first)