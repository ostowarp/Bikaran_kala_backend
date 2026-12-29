"""Tests of the part cancel: one of several sellers cancels his lines."""
from unittest import mock

from rest_framework.exceptions import NotFound, ValidationError

from apps.access.factories import add_member
from apps.core.models import AuditLog
from apps.invoices.models import InvoiceLineCancel
from apps.invoices.online import cancelling, gateway
from apps.invoices.online.errors import (
    PaymentUnavailable,
    RefundFailed,
    ShipmentStarted,
)
from apps.invoices.tests.test_online_cancel import Status
from apps.invoices.tests.test_online_store_cancel import StoreCancelBase
from apps.invoices.tests.test_online_store_cancel_api import (
    VOID,
    StoreApiBase,
)
from apps.pricing.shipping.tipax import shipment_selectors as selectors


class PartHelpers:
    def line_of(self, invoice, store):
        return invoice.lines.get(seller_store=store)

    def paid_of(self, invoice, store):
        """What the buyer paid for a store: its goods and its fee."""
        return sum(
            line.line_total + line.shipping_share
            for line in invoice.lines.filter(seller_store=store)
        )

    def part_logs(self):
        return AuditLog.objects.filter(action=cancelling.PART_CANCELLED)

    def refund_mock(self):
        return mock.patch.object(
            gateway.MockGateway, "refund", autospec=True, return_value="r"
        )

    def assert_part_untouched(self, invoice, second, other):
        self.assert_two_untouched(invoice, second, other)
        invoice.refresh_from_db()
        self.assertEqual(invoice.refunded_total, 0)
        self.assertEqual(InvoiceLineCancel.objects.count(), 0)
        self.assertEqual(self.part_logs().count(), 0)


class PartBase(PartHelpers, StoreCancelBase):
    pass


class PartApiBase(PartHelpers, StoreApiBase):
    pass


class PartSuccessTests(PartBase):
    def test_invoice_stays_and_only_the_part_is_paid_back(self):
        invoice, _second, _other = self.placed_two()
        result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        paid = self.paid_of(invoice, self.store)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(invoice.total, 280000)
        self.assertEqual(invoice.refunded_total, paid)
        self.assertEqual(result.refunded_total, paid)
        self.assertGreater(paid, 0)
        self.assertLess(paid, invoice.total)

    def test_only_the_stock_of_the_store_comes_back(self):
        invoice, second, other = self.placed_two()
        self.store_cancel(invoice)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 3)
        move = self.returns().get()
        self.assertEqual(move.change, 1)
        self.assertEqual(move.actor, self.actor)
        self.assertEqual(move.reference_id, str(invoice.pk))

    def test_the_gateway_gets_the_price_of_the_lines(self):
        invoice, _second, _other = self.placed_two()
        paid = self.paid_of(invoice, self.store)
        with self.refund_mock() as refund:
            self.store_cancel(invoice)
        refund.assert_called_once()
        self.assertEqual(
            refund.call_args.args[1:],
            (paid, f"invoice-{invoice.pk}-store-{self.store.pk}"),
        )

    def test_the_cancelled_line_is_recorded(self):
        invoice, _second, _other = self.placed_two()
        self.store_cancel(invoice)
        line = self.line_of(invoice, self.store)
        record = InvoiceLineCancel.objects.get()
        self.assertEqual(record.line, line)
        self.assertEqual(record.invoice, invoice)
        self.assertEqual(record.store, self.store)
        self.assertEqual(record.actor, self.actor)
        self.assertEqual(record.amount, self.paid_of(invoice, self.store))

    def test_log_is_a_part_cancel_of_the_store(self):
        invoice, _second, _other = self.placed_two()
        self.store_cancel(invoice)
        line = self.line_of(invoice, self.store)
        log = self.part_logs().get()
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "invoices.invoice")
        self.assertEqual(log.target_id, str(invoice.pk))
        ref = f"mock-refund-invoice-{invoice.pk}-store-{self.store.pk}"
        self.assertEqual(
            log.metadata,
            {
                "number": invoice.number,
                "amount": self.paid_of(invoice, self.store),
                "gateway": "mock",
                "refund_reference": ref,
                "lines": [line.position],
            },
        )
        self.assertEqual(self.cancel_logs().count(), 0)

    def test_the_other_seller_may_go_first(self):
        invoice, second, other = self.placed_two()
        _result, refunded = self.store_cancel(invoice, store=other)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 9)
        self.assertEqual(self.left(second, other), 5)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        paid = self.paid_of(invoice, other)
        self.assertEqual(invoice.refunded_total, paid)


class PartManyLinesTests(PartBase):
    def test_all_lines_of_the_store_go_together(self):
        third = self.offer(price="30000")
        self.put(third, 5)
        second, other = self.second_seller()
        rows = [
            self.item_row(),
            self.item_row(third, self.store, 1),
            self.item_row(second, other, 2),
        ]
        invoice, _ref = self.place(rows, total=310000)
        mine = list(
            invoice.lines.filter(seller_store=self.store).order_by(
                "position"
            )
        )
        paid = self.paid_of(invoice, self.store)
        with self.refund_mock() as refund:
            self.store_cancel(invoice)
        refund.assert_called_once()
        self.assertEqual(len(mine), 2)
        self.assertEqual(refund.call_args.args[1], paid)
        self.assertEqual(InvoiceLineCancel.objects.count(), 2)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(third), 5)
        self.assertEqual(self.left(second, other), 3)
        invoice.refresh_from_db()
        self.assertEqual(invoice.refunded_total, paid)
        log = self.part_logs().get()
        self.assertEqual(
            log.metadata["lines"], [line.position for line in mine]
        )


class PartLastSellerTests(PartBase):
    def test_the_last_seller_voids_and_gets_the_rest(self):
        invoice, second, other = self.placed_two()
        first = self.paid_of(invoice, self.store)
        self.store_cancel(invoice)
        with self.refund_mock() as refund:
            _result, refunded = self.store_cancel(invoice, store=other)
        self.assertTrue(refunded)
        self.assertEqual(
            refund.call_args.args[1:],
            (280000 - first, f"invoice-{invoice.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, 280000)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)
        self.assertEqual(self.returns().count(), 2)
        log = self.cancel_logs().get()
        self.assertEqual(log.metadata["amount"], 280000 - first)
        self.assertEqual(log.metadata["by"], "store")
        self.assertEqual(self.part_logs().count(), 1)

    def test_buyer_cancel_returns_only_what_is_left(self):
        invoice, second, other = self.placed_two()
        first = self.paid_of(invoice, self.store)
        self.store_cancel(invoice)
        with self.refund_mock() as refund:
            _result, refunded = self.cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(
            refund.call_args.args[1:],
            (280000 - first, f"invoice-{invoice.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, 280000)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)
        self.assertEqual(self.returns().count(), 2)

    def test_platform_cancel_returns_only_what_is_left(self):
        invoice, second, other = self.placed_two()
        first = self.paid_of(invoice, other)
        self.store_cancel(invoice, store=other)
        with self.refund_mock() as refund:
            _result, refunded = cancelling.cancel_platform_order(
                actor=self.actor, invoice_id=invoice.pk
            )
        self.assertTrue(refunded)
        self.assertEqual(
            refund.call_args.args[1:],
            (280000 - first, f"invoice-{invoice.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)
        self.assertEqual(self.returns().count(), 2)


class PartAgainTests(PartBase):
    def test_same_store_again_changes_nothing(self):
        invoice, second, other = self.placed_two()
        self.store_cancel(invoice)
        paid = self.paid_of(invoice, self.store)
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            again, refunded = self.store_cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "issued")
        invoice.refresh_from_db()
        self.assertEqual(invoice.refunded_total, paid)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 3)
        self.assertEqual(self.returns().count(), 1)
        self.assertEqual(InvoiceLineCancel.objects.count(), 1)
        self.assertEqual(self.part_logs().count(), 1)


class PartThreeSellersTests(PartBase):
    def test_two_part_cancels_add_up(self):
        second, other = self.second_seller()
        third, another = self.second_seller()
        rows = [
            self.item_row(),
            self.item_row(second, other, 2),
            self.item_row(third, another, 2),
        ]
        invoice, _ref = self.place(rows, total=420000)
        paid = self.paid_of(invoice, self.store)
        paid += self.paid_of(invoice, other)
        self.store_cancel(invoice)
        self.store_cancel(invoice, store=other)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(invoice.refunded_total, paid)
        self.assertEqual(InvoiceLineCancel.objects.count(), 2)


class PartGuardTests(PartBase):
    def test_waiting_or_registered_parcel_stops_it(self):
        for status in (Status.PENDING, Status.REGISTERED):
            with self.subTest(status=status):
                invoice, second, other = self.placed_two()
                self.shipment(invoice, status)
                with self.assertRaises(ShipmentStarted):
                    self.store_cancel(invoice)
                invoice.refresh_from_db()
                self.assertEqual(invoice.refunded_total, 0)
                self.assertEqual(InvoiceLineCancel.objects.count(), 0)
                self.assertEqual(self.part_logs().count(), 0)
                self.assertEqual(self.returns().count(), 0)

    def test_failed_parcel_does_not_stop_it(self):
        invoice, _second, _other = self.placed_two()
        self.shipment(invoice, Status.FAILED)
        _result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(self.left(), 10)

    def test_refund_failure_changes_nothing(self):
        invoice, second, other = self.placed_two()
        with mock.patch.object(
            gateway.MockGateway, "refund", side_effect=RefundFailed()
        ):
            with self.assertRaises(RefundFailed):
                self.store_cancel(invoice)
        self.assert_part_untouched(invoice, second, other)

    def test_stock_failure_changes_nothing(self):
        invoice, second, other = self.placed_two()
        with mock.patch.object(
            cancelling.stock_services,
            "apply_movement",
            side_effect=ValidationError({"change": ["boom"]}),
        ):
            with self.assertRaises(ValidationError):
                self.store_cancel(invoice)
        self.assert_part_untouched(invoice, second, other)

    def test_no_gateway_changes_nothing(self):
        invoice, second, other = self.placed_two()
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            with self.assertRaises(PaymentUnavailable):
                self.store_cancel(invoice)
        self.assert_part_untouched(invoice, second, other)


class PartApiTests(PartApiBase):
    def test_part_cancel_is_200(self):
        invoice, second, other = self.placed_two()
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        paid = self.paid_of(invoice, self.store)
        self.assertEqual(data["status"], "issued")
        self.assertEqual(data["total"], 280000)
        self.assertIs(data["refunded"], True)
        self.assertEqual(data["refunded_total"], paid)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 3)

    def test_the_other_seller_may_cancel_his_lines(self):
        invoice, second, other = self.placed_two()
        rival, _member = add_member(other, [VOID])
        response = self.go(invoice.pk, user=rival, store=other)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "issued")
        self.assertEqual(self.left(), 9)
        self.assertEqual(self.left(second, other), 5)

    def test_the_last_seller_voids_the_order(self):
        invoice, _second, other = self.placed_two()
        rival, _member = add_member(other, [VOID])
        self.go(invoice.pk)
        response = self.go(invoice.pk, user=rival, store=other)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "void")
        self.assertIs(data["refunded"], True)
        self.assertEqual(data["refunded_total"], 280000)

    def test_again_is_200_without_a_refund(self):
        invoice, _second, _other = self.placed_two()
        first = self.go(invoice.pk).json()
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "issued")
        self.assertIs(data["refunded"], False)
        self.assertEqual(data["refunded_total"], first["refunded_total"])

    def test_waiting_parcel_is_409(self):
        invoice, second, other = self.placed_two()
        self.shipment(invoice, Status.PENDING)
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.code(response), "shipment_started")
        self.assert_part_untouched(invoice, second, other)


class PartParcelTests(PartBase):
    def test_cancelled_lines_are_not_in_a_parcel(self):
        invoice, _second, other = self.placed_two()
        own = selectors.find_origin_warehouse(invoice, self.store)
        self.assertEqual(own.store_id, self.store.pk)
        self.store_cancel(invoice)
        with self.assertRaises(NotFound):
            selectors.find_origin_warehouse(invoice, self.store)
        with self.assertRaises(NotFound):
            selectors.collect_parcel(invoice, self.store)
        kept = selectors.find_origin_warehouse(invoice, other)
        self.assertEqual(kept.store_id, other.pk)