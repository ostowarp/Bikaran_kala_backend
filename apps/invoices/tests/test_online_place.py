"""Tests of place_checkout: the order, the stock and the payment."""
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.online import gateway, placing
from apps.invoices.online.errors import (
    PaymentFailed,
    PaymentUnavailable,
    PriceChanged,
)
from apps.invoices.sales import services as sale_services
from apps.invoices.tests.test_online_preview import ROW_WORD, PreviewBase


class PlaceBase(PreviewBase):
    """The mock gateway is switched on, whatever .env says."""

    def setUp(self):
        super().setUp()
        self.enterContext(self.settings(ONLINE_PAYMENT_GATEWAY="mock"))

    def place(self, rows, total=240000):
        return placing.place_checkout(
            buyer=self.buyer,
            receiver=dict(self.receiver),
            rows=rows,
            expected_total=total,
        )

    def left(self, variant=None, owner=None):
        item = StockItem.objects.get(
            variant=variant or self.variant, owner=owner or self.store
        )
        return item.quantity

    def second_seller(self):
        owner, other, other_wh = self.other_seller()
        second = self.offer(store=other, owner=owner, price="50000")
        self.put(second, 5, warehouse=other_wh, owner=other)
        return second, other

    def break_stock(self, only=None):
        """The stock ledger refuses all rows, or only one variant."""
        real = placing.stock_services.apply_movement

        def apply(**kwargs):
            if only is None or kwargs["variant"].pk == only.pk:
                raise ValidationError({"change": ["boom"]})
            return real(**kwargs)

        return mock.patch.object(
            placing.stock_services, "apply_movement", side_effect=apply
        )

    def assert_nothing_saved(self):
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)
        paid = AuditLog.objects.filter(action=placing.PAID)
        self.assertEqual(paid.count(), 0)
        self.assertEqual(self.left(), 10)


class PlaceSuccessTests(PlaceBase):
    def test_order_is_saved(self):
        invoice, reference = self.place([self.item_row(quantity=2)])
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(invoice.kind, rules.KIND_ONLINE)
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(invoice.buyer_id, self.buyer.pk)
        self.assertEqual(invoice.payment_method, "mock")
        self.assertEqual(invoice.subtotal, 200000)
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.total, 240000)
        self.assertEqual(invoice.lines.count(), 1)
        self.assertEqual(reference, f"mock-invoice-{invoice.pk}")

    def test_stock_is_taken_and_in_the_ledger(self):
        invoice, _reference = self.place([self.item_row(quantity=2)])
        self.assertEqual(self.left(), 8)
        move = StockMovement.objects.get()
        self.assertEqual(move.kind, "sale_out")
        self.assertEqual(move.change, -2)
        self.assertEqual(move.actor, self.buyer)
        self.assertEqual(move.reference_type, sale_services.REFERENCE_TYPE)
        self.assertEqual(move.reference_id, str(invoice.pk))

    def test_payment_is_in_the_audit_log(self):
        invoice, reference = self.place([self.item_row(quantity=2)])
        log = AuditLog.objects.get(action=placing.PAID)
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
                "payment_reference": reference,
            },
        )

    def test_two_sellers_are_both_taken(self):
        second, other = self.second_seller()
        rows = [self.item_row(), self.item_row(second, other, 2)]
        invoice, _reference = self.place(rows, 280000)
        self.assertEqual(invoice.shipping_total, 80000)
        self.assertEqual(self.left(), 9)
        self.assertEqual(self.left(second, other), 3)
        self.assertEqual(StockMovement.objects.count(), 2)

    def test_stock_goes_out_in_warehouse_order(self):
        second, other = self.second_seller()
        rows = [self.item_row(second, other, 2), self.item_row()]
        real = placing.stock_services.apply_movement
        with mock.patch.object(
            placing.stock_services, "apply_movement", side_effect=real
        ) as spy:
            self.place(rows, 280000)
        order = [call.kwargs["variant"].pk for call in spy.call_args_list]
        self.assertEqual(order, [self.variant.pk, second.pk])


class PlaceRefusalTests(PlaceBase):
    def test_wrong_total_is_a_conflict(self):
        for total in (0, 239999, 240001):
            with self.subTest(total=total):
                with self.assertRaises(PriceChanged):
                    self.place([self.item_row(quantity=2)], total)
                self.assert_nothing_saved()

    def test_gateway_is_not_charged_after_a_conflict(self):
        with mock.patch.object(gateway.MockGateway, "charge") as charge:
            with self.assertRaises(PriceChanged):
                self.place([self.item_row(quantity=2)], 1)
        charge.assert_not_called()

    def test_short_stock_is_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            self.place([self.item_row(quantity=11)], 1140000)
        texts = [str(text) for text in ctx.exception.detail["lines"]]
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} 1:"))
        self.assert_nothing_saved()

    def test_second_order_cannot_take_what_is_gone(self):
        self.place([self.item_row(quantity=6)], 640000)
        with self.assertRaises(ValidationError):
            self.place([self.item_row(quantity=6)], 640000)
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(self.left(), 4)

    def test_bad_row_is_refused(self):
        bad = self.item_row()
        bad["variant_id"] = 999999999
        with self.assertRaises(ValidationError):
            self.place([self.item_row(), bad])
        self.assert_nothing_saved()

    def test_bad_receiver_is_refused(self):
        self.receiver["phone"] = "123"
        with self.assertRaises(ValidationError):
            self.place([self.item_row(quantity=2)])
        self.assert_nothing_saved()

    def test_nothing_is_locked_when_the_gateway_is_off(self):
        for value in ("", "stripe"):
            with self.subTest(value=value):
                with self.settings(ONLINE_PAYMENT_GATEWAY=value):
                    with mock.patch.object(
                        placing.services, "prepare_lines"
                    ) as spy:
                        with self.assertRaises(PaymentUnavailable):
                            self.place([self.item_row(quantity=2)])
                spy.assert_not_called()
                self.assert_nothing_saved()


class PlaceFailureTests(PlaceBase):
    def test_gateway_failure_rolls_everything_back(self):
        seen = []

        def refuse(amount, reference):
            seen.append(
                (
                    amount,
                    reference.startswith("invoice-"),
                    Invoice.objects.count(),
                    StockMovement.objects.count(),
                )
            )
            raise PaymentFailed()

        with mock.patch.object(
            gateway.MockGateway, "charge", side_effect=refuse
        ):
            with self.assertRaises(PaymentFailed):
                self.place([self.item_row(quantity=2)])
        self.assertEqual(seen, [(240000, True, 1, 1)])
        self.assert_nothing_saved()

    def test_one_row_fails_and_all_is_rolled_back(self):
        second, other = self.second_seller()
        rows = [self.item_row(), self.item_row(second, other, 2)]
        with self.break_stock(only=second):
            with self.assertRaises(ValidationError) as ctx:
                self.place(rows, 280000)
        self.assertEqual(list(ctx.exception.detail), ["lines"])
        texts = [str(text) for text in ctx.exception.detail["lines"]]
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} 2:"))
        self.assertIn("boom", texts[0])
        self.assert_nothing_saved()
        self.assertEqual(self.left(second, other), 5)

    def test_every_error_is_reported_in_row_order(self):
        second, other = self.second_seller()
        rows = [self.item_row(second, other, 2), self.item_row()]
        with self.break_stock():
            with self.assertRaises(ValidationError) as ctx:
                self.place(rows, 280000)
        texts = [str(text) for text in ctx.exception.detail["lines"]]
        self.assertEqual(len(texts), 2)
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} 1:"))
        self.assertTrue(texts[1].startswith(f"{ROW_WORD} 2:"))


class ErrorAndGatewayTests(SimpleTestCase):
    def test_error_codes(self):
        cases = (
            (PriceChanged, 409, "price_changed"),
            (PaymentFailed, 402, "payment_failed"),
            (PaymentUnavailable, 503, "payment_unavailable"),
        )
        for cls, status, code in cases:
            with self.subTest(code=code):
                error = cls()
                self.assertEqual(error.status_code, status)
                self.assertEqual(error.get_codes(), code)

    def test_mock_gateway_charges(self):
        mock_gateway = gateway.MockGateway()
        self.assertEqual(mock_gateway.name, "mock")
        self.assertEqual(mock_gateway.charge(5, "r-1"), "mock-r-1")

    def test_only_a_known_name_switches_it_on(self):
        with self.settings(ONLINE_PAYMENT_GATEWAY="mock"):
            self.assertEqual(gateway.get_gateway().name, "mock")
        for value in ("", "stripe"):
            with self.subTest(value=value):
                with self.settings(ONLINE_PAYMENT_GATEWAY=value):
                    with self.assertRaises(PaymentUnavailable):
                        gateway.get_gateway()