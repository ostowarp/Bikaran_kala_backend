"""Tests of the purchase invoice receive API (POST .../receive/)."""
from decimal import Decimal

from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, StoreProduct
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices.models import PurchaseReceipt
from apps.invoices.tests import test_purchase_api_read as read
from apps.invoices.tests.purchase_api_base import receive_url
from apps.invoices.tests.test_purchase_api_create import INVOICE_KEYS

RECEIPT_KEYS = {"received_at", "received_by_id"}
MISSING_ID = 999999999


class ReceiveBase(read.ReadBase):
    def stock_of(self, variant, warehouse=None):
        item = StockItem.objects.filter(
            warehouse=warehouse or self.warehouse,
            variant=variant,
            owner=self.store,
        ).first()
        return item.quantity if item else None

    def second_variant(self):
        product = make_product(
            created_by=self.owner, store=self.store, name="Gadget"
        )
        variant = make_variant(product, name="Mini")
        StoreProduct.objects.create(
            store=self.store, variant=variant, created_by=self.owner
        )
        return variant

    def approved_variant(self):
        product = make_product(
            created_by=self.owner,
            store=self.store,
            name="Approved",
            status=CatalogProduct.Status.APPROVED,
        )
        variant = make_variant(product, name="Std")
        StoreProduct.objects.create(
            store=self.store, variant=variant, created_by=self.owner
        )
        return variant

    def call(self, method, invoice_id, user=None):
        client = client_for(user or self.keeper)
        url = receive_url(self.store.pk, invoice_id)
        return getattr(client, method)(url, {}, format="json")


class ReceivePermissionTests(ReceiveBase):
    def setUp(self):
        super().setUp()
        self.invoice_id = self.purchase_via_api()

    def test_anonymous_is_rejected(self):
        url = receive_url(self.store.pk, self.invoice_id)
        response = client_for().post(url, {}, format="json")
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_outsider_gets_404(self):
        response = self.receive(self.invoice_id, self.outsider)
        self.assertEqual(response.status_code, 404)

    def test_member_of_another_store_gets_404(self):
        response = self.receive(self.invoice_id, self.other_owner)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permissions_gets_403(self):
        response = self.receive(self.invoice_id, self.no_perms)
        self.assertEqual(response.status_code, 403)

    def test_viewer_cannot_receive(self):
        response = self.receive(self.invoice_id, self.viewer_only)
        self.assertEqual(response.status_code, 403)

    def test_buyer_cannot_receive(self):
        response = self.receive(self.invoice_id, self.buyer)
        self.assertEqual(response.status_code, 403)

    def test_warehouse_keeper_can_receive(self):
        response = self.receive(self.invoice_id, self.keeper)
        self.assertEqual(response.status_code, 200, response.data)

    def test_denied_requests_receive_nothing(self):
        self.receive(self.invoice_id, self.buyer)
        self.receive(self.invoice_id, self.viewer_only)
        self.receive(self.invoice_id, self.outsider)
        self.assertEqual(PurchaseReceipt.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)


class ReceiveMethodTests(ReceiveBase):
    def setUp(self):
        super().setUp()
        self.invoice_id = self.purchase_via_api()

    def test_get_is_not_allowed(self):
        response = self.call("get", self.invoice_id)
        self.assertEqual(response.status_code, 405)

    def test_put_is_not_allowed(self):
        response = self.call("put", self.invoice_id)
        self.assertEqual(response.status_code, 405)

    def test_patch_is_not_allowed(self):
        response = self.call("patch", self.invoice_id)
        self.assertEqual(response.status_code, 405)

    def test_delete_is_not_allowed(self):
        response = self.call("delete", self.invoice_id)
        self.assertEqual(response.status_code, 405)

    def test_multipart_is_not_supported(self):
        url = receive_url(self.store.pk, self.invoice_id)
        response = client_for(self.keeper).post(
            url, {}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)


class ReceiveResultTests(ReceiveBase):
    def test_output_is_the_invoice_with_receipt(self):
        invoice_id = self.purchase_via_api()
        response = self.receive(invoice_id)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), INVOICE_KEYS)
        self.assertEqual(response.data["id"], invoice_id)
        self.assertEqual(len(response.data["lines"]), 1)

    def test_receipt_belongs_to_the_receiver(self):
        invoice_id = self.purchase_via_api()
        receipt = self.receive(invoice_id).data["receipt"]
        self.assertEqual(set(receipt), RECEIPT_KEYS)
        self.assertEqual(receipt["received_by_id"], self.keeper.pk)
        self.assertIsNotNone(receipt["received_at"])
        self.assertEqual(PurchaseReceipt.objects.count(), 1)

    def test_stock_enters_the_invoice_warehouse(self):
        invoice_id = self.purchase_via_api()
        self.assertIsNone(self.stock_of(self.variant))
        self.receive(invoice_id)
        self.assertEqual(self.stock_of(self.variant), Decimal("3"))

    def test_movement_points_to_the_invoice(self):
        invoice_id = self.purchase_via_api()
        self.receive(invoice_id)
        move = StockMovement.objects.get(stock_item__variant=self.variant)
        self.assertEqual(move.kind, "purchase_in")
        self.assertEqual(move.change, Decimal("3"))
        self.assertEqual(move.reference_type, "invoices.invoice")
        self.assertEqual(move.reference_id, str(invoice_id))
        self.assertEqual(move.actor, self.keeper)

    def test_two_lines_give_two_stock_items(self):
        other = self.second_variant()
        lines = [
            {
                "variant_id": self.variant.pk,
                "quantity": "2",
                "unit_price": 1000,
            },
            {
                "variant_id": other.pk,
                "quantity": "4",
                "unit_price": 500,
            },
        ]
        invoice_id = self.create(body=self.body(lines=lines)).data["id"]
        self.assertEqual(self.receive(invoice_id).status_code, 200)
        self.assertEqual(self.stock_of(self.variant), Decimal("2"))
        self.assertEqual(self.stock_of(other), Decimal("4"))
        self.assertEqual(StockMovement.objects.count(), 2)

    def test_stock_adds_up_over_two_invoices(self):
        first = self.purchase_via_api()
        second = self.purchase_via_api()
        self.receive(first)
        self.receive(second)
        self.assertEqual(self.stock_of(self.variant), Decimal("6"))

    def central_invoice(self, variant):
        body = self.body(
            warehouse_id=self.central.pk,
            lines=[
                {
                    "variant_id": variant.pk,
                    "quantity": "3",
                    "unit_price": 100000,
                }
            ],
        )
        return self.create(body=body).data["id"]

    def test_central_warehouse_receipt(self):
        variant = self.approved_variant()
        invoice_id = self.central_invoice(variant)
        response = self.receive(invoice_id)
        self.assertEqual(response.status_code, 200, response.data)
        stock = self.stock_of(variant, self.central)
        self.assertEqual(stock, Decimal("3"))

    def test_unapproved_product_is_not_received_centrally(self):
        invoice_id = self.central_invoice(self.variant)
        response = self.receive(invoice_id)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("lines", details(response))
        self.assertEqual(PurchaseReceipt.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)
        self.assertEqual(StockItem.objects.count(), 0)

    def test_receipt_audit_log(self):
        invoice_id = self.purchase_via_api()
        self.receive(invoice_id)
        logs = AuditLog.objects.filter(action="invoice.purchase_received")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs[0].store_id, self.store.pk)
        self.assertEqual(logs[0].actor, self.keeper)
        self.assertEqual(logs[0].target_type, "invoices.purchasereceipt")

    def test_stock_audit_log(self):
        invoice_id = self.purchase_via_api()
        self.receive(invoice_id)
        logs = AuditLog.objects.filter(action="stock.purchase_in")
        self.assertEqual(logs.count(), 1)

    def test_invoice_values_do_not_change(self):
        created = self.create().data
        data = self.receive(created["id"]).data
        for key in (
            "number",
            "status",
            "warehouse_id",
            "subtotal",
            "discount_total",
            "tax_total",
            "total",
            "note",
        ):
            self.assertEqual(data[key], created[key], key)


class ReceiveRejectTests(ReceiveBase):
    def test_second_receipt_gives_400_on_invoice(self):
        invoice_id = self.purchase_via_api()
        self.receive(invoice_id)
        response = self.receive(invoice_id)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("invoice", details(response))
        self.assertEqual(self.stock_of(self.variant), Decimal("3"))
        self.assertEqual(PurchaseReceipt.objects.count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_unknown_body_field_is_rejected(self):
        invoice_id = self.purchase_via_api()
        url = receive_url(self.store.pk, invoice_id)
        response = client_for(self.keeper).post(
            url, {"foo": 1}, format="json"
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("foo", details(response))
        self.assertEqual(PurchaseReceipt.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_no_body_is_accepted(self):
        invoice_id = self.purchase_via_api()
        url = receive_url(self.store.pk, invoice_id)
        response = client_for(self.keeper).post(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_missing_invoice_gives_404(self):
        response = self.receive(MISSING_ID)
        self.assertEqual(response.status_code, 404)

    def test_invoice_of_another_store_gives_404(self):
        foreign = self.other_store_invoice()
        response = self.receive(foreign.pk)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(PurchaseReceipt.objects.count(), 0)

    def test_sale_invoice_gives_404(self):
        sale = self.sale_invoice()
        response = self.receive(sale.pk)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(PurchaseReceipt.objects.count(), 0)

    def test_own_invoice_through_another_store_gives_404(self):
        invoice_id = self.purchase_via_api()
        url = receive_url(self.other_store.pk, invoice_id)
        response = client_for(self.other_owner).post(
            url, {}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(PurchaseReceipt.objects.count(), 0)