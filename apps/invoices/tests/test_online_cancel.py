"""Tests of cancel_order: void, stock back, refund, one transaction."""
from unittest import mock

from rest_framework.exceptions import NotFound, ValidationError

from apps.core.models import AuditLog
from apps.inventory.models import StockMovement, Warehouse
from apps.invoices.online import cancelling, gateway
from apps.invoices.online.errors import (
    PaymentUnavailable,
    RefundFailed,
    ShipmentStarted,
)
from apps.invoices.tests.test_online_place import PlaceBase
from apps.pricing.models import TipaxShipment

Status = TipaxShipment.Status


class CancelBase(PlaceBase):
    def placed(self, quantity=2, total=240000):
        invoice, _ref = self.place(
            [self.item_row(quantity=quantity)], total=total
        )
        return invoice

    def cancel(self, invoice):
        return cancelling.cancel_order(
            buyer=self.buyer, invoice_id=invoice.pk
        )

    def shipment(self, invoice, status):
        return TipaxShipment.objects.create(
            invoice=invoice,
            store=self.store,
            status=status,
            secondary_trace_code="t-%s" % status,
            tracking_code="TRK-1",
            origin_latitude="35.7",
            origin_longitude="51.4",
        )

    def returns(self):
        return StockMovement.objects.filter(kind="sale_return")

    def cancel_logs(self):
        return AuditLog.objects.filter(action=cancelling.CANCELLED)

    def assert_still_paid(self, invoice, left=8):
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(self.left(), left)
        self.assertEqual(self.returns().count(), 0)
        self.assertEqual(self.cancel_logs().count(), 0)


class CancelSuccessTests(CancelBase):
    def test_invoice_becomes_void(self):
        invoice = self.placed()
        result, refunded = self.cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(result.pk, invoice.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.total, 240000)

    def test_stock_comes_back_and_is_in_the_ledger(self):
        invoice = self.placed()
        self.cancel(invoice)
        self.assertEqual(self.left(), 10)
        move = self.returns().get()
        self.assertEqual(move.change, 2)
        self.assertEqual(move.quantity_after, 10)
        self.assertEqual(move.actor, self.buyer)
        self.assertEqual(move.reference_id, str(invoice.pk))

    def test_refund_is_in_the_audit_log(self):
        invoice = self.placed()
        self.cancel(invoice)
        log = self.cancel_logs().get()
        self.assertEqual(log.actor, self.buyer)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.target_type, "invoices.invoice")
        self.assertEqual(log.target_id, str(invoice.pk))
        self.assertEqual(
            log.metadata,
            {
                "number": invoice.number,
                "total": 240000,
                "gateway": "mock",
                "amount": 240000,
                "refund_reference": f"mock-refund-invoice-{invoice.pk}",
                "by": "buyer",
            },
        )

    def test_the_whole_total_is_refunded(self):
        invoice = self.placed()
        with mock.patch.object(
            gateway.MockGateway, "refund", autospec=True, return_value="r"
        ) as refund:
            self.cancel(invoice)
        refund.assert_called_once()
        self.assertEqual(
            refund.call_args.args[1:], (240000, f"invoice-{invoice.pk}")
        )

    def test_two_sellers_get_their_goods_back(self):
        second, other = self.second_seller()
        rows = [self.item_row(), self.item_row(second, other, 2)]
        invoice, _ref = self.place(rows, total=280000)
        self.assertEqual(self.left(second, other), 3)
        self.cancel(invoice)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)
        self.assertEqual(self.returns().count(), 2)

    def test_goods_go_back_even_if_the_warehouse_is_off(self):
        invoice = self.placed()
        Warehouse.objects.filter(store=self.store).update(is_active=False)
        self.cancel(invoice)
        self.assertEqual(self.left(), 10)


class CancelAgainTests(CancelBase):
    def test_second_cancel_changes_nothing(self):
        invoice = self.placed()
        self.cancel(invoice)
        again, refunded = self.cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertEqual(self.cancel_logs().count(), 1)

    def test_void_order_is_returned_without_a_gateway(self):
        invoice = self.placed()
        self.cancel(invoice)
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            again, refunded = self.cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")

    def test_unknown_order_is_not_found(self):
        with self.assertRaises(NotFound):
            cancelling.cancel_order(buyer=self.buyer, invoice_id=999999)


class CancelShipmentTests(CancelBase):
    def test_waiting_parcel_stops_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.PENDING)
        with self.assertRaises(ShipmentStarted):
            self.cancel(invoice)
        self.assert_still_paid(invoice)

    def test_registered_parcel_stops_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.REGISTERED)
        with self.assertRaises(ShipmentStarted):
            self.cancel(invoice)
        self.assert_still_paid(invoice)

    def test_failed_parcel_does_not_stop_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.FAILED)
        _result, refunded = self.cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)

    def test_cancelled_parcel_does_not_stop_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.CANCELLED)
        _result, refunded = self.cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)


class CancelRollbackTests(CancelBase):
    def test_refund_failure_changes_nothing(self):
        invoice = self.placed()
        with mock.patch.object(
            gateway.MockGateway, "refund", side_effect=RefundFailed()
        ):
            with self.assertRaises(RefundFailed):
                self.cancel(invoice)
        self.assert_still_paid(invoice)

    def test_stock_failure_changes_nothing(self):
        invoice = self.placed()
        with mock.patch.object(
            cancelling.stock_services,
            "apply_movement",
            side_effect=ValidationError({"change": ["boom"]}),
        ):
            with self.assertRaises(ValidationError):
                self.cancel(invoice)
        self.assert_still_paid(invoice)

    def test_no_gateway_changes_nothing(self):
        invoice = self.placed()
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            with self.assertRaises(PaymentUnavailable):
                self.cancel(invoice)
        self.assert_still_paid(invoice)