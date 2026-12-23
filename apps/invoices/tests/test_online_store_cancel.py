"""Tests of cancel_store_order: one seller cancels his own paid order."""
from unittest import mock

from rest_framework.exceptions import NotFound, ValidationError

from apps.access.factories import make_user
from apps.inventory.models import StockMovement
from apps.invoices.online import cancelling, gateway
from apps.invoices.online.errors import (
    MultiSellerOrder,
    PaymentUnavailable,
    RefundFailed,
    ShipmentStarted,
)
from apps.invoices.tests.test_online_cancel import CancelBase, Status


class StoreCancelBase(CancelBase):
    def setUp(self):
        super().setUp()
        self.actor = make_user()

    def store_cancel(self, invoice, store=None, actor=None):
        return cancelling.cancel_store_order(
            store=store or self.store,
            actor=actor or self.actor,
            invoice_id=invoice.pk,
        )

    def placed_two(self):
        second, other = self.second_seller()
        rows = [self.item_row(), self.item_row(second, other, 2)]
        invoice, _ref = self.place(rows, total=280000)
        return invoice, second, other

    def assert_two_untouched(self, invoice, second, other):
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(self.left(), 9)
        self.assertEqual(self.left(second, other), 3)
        self.assertEqual(self.returns().count(), 0)
        self.assertEqual(self.cancel_logs().count(), 0)


class StoreCancelSuccessTests(StoreCancelBase):
    def test_invoice_becomes_void(self):
        invoice = self.placed()
        result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(result.pk, invoice.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.total, 240000)

    def test_stock_comes_back_for_the_seller(self):
        invoice = self.placed()
        self.store_cancel(invoice)
        self.assertEqual(self.left(), 10)
        move = self.returns().get()
        self.assertEqual(move.change, 2)
        self.assertEqual(move.quantity_after, 10)
        self.assertEqual(move.actor, self.actor)
        self.assertEqual(move.reference_id, str(invoice.pk))

    def test_the_whole_total_is_refunded(self):
        invoice = self.placed()
        with mock.patch.object(
            gateway.MockGateway, "refund", autospec=True, return_value="r"
        ) as refund:
            self.store_cancel(invoice)
        refund.assert_called_once()
        self.assertEqual(
            refund.call_args.args[1:], (240000, f"invoice-{invoice.pk}")
        )

    def test_log_names_the_store_and_the_seller(self):
        invoice = self.placed()
        self.store_cancel(invoice)
        log = self.cancel_logs().get()
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "invoices.invoice")
        self.assertEqual(log.target_id, str(invoice.pk))
        self.assertEqual(
            log.metadata,
            {
                "number": invoice.number,
                "total": 240000,
                "gateway": "mock",
                "refund_reference": f"mock-refund-invoice-{invoice.pk}",
                "by": "store",
            },
        )


class StoreCancelAgainTests(StoreCancelBase):
    def test_second_cancel_changes_nothing(self):
        invoice = self.placed()
        self.store_cancel(invoice)
        again, refunded = self.store_cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertEqual(self.cancel_logs().count(), 1)

    def test_buyer_cancel_after_the_seller_changes_nothing(self):
        invoice = self.placed()
        self.store_cancel(invoice)
        again, refunded = self.cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertEqual(self.cancel_logs().count(), 1)

    def test_void_order_is_returned_without_a_gateway(self):
        invoice = self.placed()
        self.store_cancel(invoice)
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            again, refunded = self.store_cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")

    def test_void_order_of_two_sellers_is_returned_as_it_is(self):
        invoice, _second, _other = self.placed_two()
        self.cancel(invoice)
        again, refunded = self.store_cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")
        self.assertEqual(StockMovement.objects.count(), 4)
        self.assertEqual(self.cancel_logs().count(), 1)


class StoreCancelNotFoundTests(StoreCancelBase):
    def test_unknown_order_is_not_found(self):
        with self.assertRaises(NotFound):
            cancelling.cancel_store_order(
                store=self.store, actor=self.actor, invoice_id=999999
            )

    def test_store_without_a_line_of_the_order_is_not_found(self):
        invoice = self.placed()
        _owner, stranger, _wh = self.other_seller()
        with self.assertRaises(NotFound):
            self.store_cancel(invoice, store=stranger)
        self.assert_still_paid(invoice)


class StoreCancelTwoSellersTests(StoreCancelBase):
    def test_each_of_the_two_sellers_gets_409(self):
        invoice, second, other = self.placed_two()
        for store in (self.store, other):
            with self.subTest(store=store.pk):
                with self.assertRaises(MultiSellerOrder):
                    self.store_cancel(invoice, store=store)
        self.assert_two_untouched(invoice, second, other)

    def test_the_buyer_may_still_cancel_the_whole_order(self):
        invoice, second, other = self.placed_two()
        with self.assertRaises(MultiSellerOrder):
            self.store_cancel(invoice)
        _result, refunded = self.cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)


class StoreCancelShipmentTests(StoreCancelBase):
    def test_waiting_parcel_stops_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.PENDING)
        with self.assertRaises(ShipmentStarted):
            self.store_cancel(invoice)
        self.assert_still_paid(invoice)

    def test_registered_parcel_stops_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.REGISTERED)
        with self.assertRaises(ShipmentStarted):
            self.store_cancel(invoice)
        self.assert_still_paid(invoice)

    def test_failed_parcel_does_not_stop_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.FAILED)
        _result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)

    def test_cancelled_parcel_does_not_stop_the_cancel(self):
        invoice = self.placed()
        self.shipment(invoice, Status.CANCELLED)
        _result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)


class StoreCancelRollbackTests(StoreCancelBase):
    def test_refund_failure_changes_nothing(self):
        invoice = self.placed()
        with mock.patch.object(
            gateway.MockGateway, "refund", side_effect=RefundFailed()
        ):
            with self.assertRaises(RefundFailed):
                self.store_cancel(invoice)
        self.assert_still_paid(invoice)

    def test_stock_failure_changes_nothing(self):
        invoice = self.placed()
        with mock.patch.object(
            cancelling.stock_services,
            "apply_movement",
            side_effect=ValidationError({"change": ["boom"]}),
        ):
            with self.assertRaises(ValidationError):
                self.store_cancel(invoice)
        self.assert_still_paid(invoice)

    def test_no_gateway_changes_nothing(self):
        invoice = self.placed()
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            with self.assertRaises(PaymentUnavailable):
                self.store_cancel(invoice)
        self.assert_still_paid(invoice)