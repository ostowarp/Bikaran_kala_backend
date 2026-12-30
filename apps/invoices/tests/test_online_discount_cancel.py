"""Tests of cancel and expiry for an online order with a discount."""
from datetime import timedelta

from django.utils import timezone

from apps.invoices.online import placing
from apps.invoices.online.errors import PriceChanged
from apps.invoices.tests.test_online_discount import DiscountBase
from apps.invoices.tests.test_online_partial_cancel import PartBase


class DiscountCancelBase(PartBase):
    discount = DiscountBase.discount

    def placed_discounted(self):
        """Two sellers; the second one has 50 percent off."""
        second, other = self.second_seller()
        self.discount(50, second, other)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        invoice, _ref = self.place(rows, total=230000)
        return invoice, second, other


class DiscountCancelTests(DiscountCancelBase):
    def test_whole_cancel_refunds_the_discounted_total(self):
        self.discount(20)
        invoice = self.placed(total=200000)
        with self.refund_mock() as refund:
            self.cancel(invoice)
        refund.assert_called_once()
        self.assertEqual(
            refund.call_args.args[1:], (200000, f"invoice-{invoice.pk}")
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, 200000)
        self.assertEqual(self.left(), 10)

    def test_lines_and_shipping_add_up_to_the_total(self):
        invoice, _second, other = self.placed_discounted()
        paid = self.paid_of(invoice, self.store)
        paid += self.paid_of(invoice, other)
        self.assertEqual(paid, 230000)
        self.assertEqual(self.line_of(invoice, other).line_total, 50000)

    def test_part_cancel_of_the_discounted_seller(self):
        invoice, _second, other = self.placed_discounted()
        paid = self.paid_of(invoice, other)
        with self.refund_mock() as refund:
            self.store_cancel(invoice, store=other)
        self.assertEqual(
            refund.call_args.args[1:],
            (paid, f"invoice-{invoice.pk}-store-{other.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(invoice.refunded_total, paid)
        self.assertGreaterEqual(paid, 50000)

    def test_discounted_part_then_last_seller_pays_back_all(self):
        invoice, _second, other = self.placed_discounted()
        self.store_cancel(invoice, store=other)
        paid = self.paid_of(invoice, other)
        with self.refund_mock() as refund:
            self.store_cancel(invoice)
        self.assertEqual(
            refund.call_args.args[1:],
            (230000 - paid, f"invoice-{invoice.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, 230000)

    def test_part_of_the_first_seller_then_the_discounted_last(self):
        invoice, _second, other = self.placed_discounted()
        self.store_cancel(invoice)
        paid = self.paid_of(invoice, self.store)
        with self.refund_mock() as refund:
            self.store_cancel(invoice, store=other)
        self.assertEqual(
            refund.call_args.args[1:],
            (230000 - paid, f"invoice-{invoice.pk}"),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, 230000)


class DiscountExpiryTests(DiscountCancelBase):
    def place_at(self, at):
        return placing.place_checkout(
            buyer=self.buyer,
            receiver=dict(self.receiver),
            rows=[self.item_row(quantity=2)],
            expected_total=200000,
            at=at,
        )

    def test_discount_that_ended_before_the_order_is_refused(self):
        now = timezone.now()
        self.discount(20, ends_at=now + timedelta(hours=1))
        with self.assertRaises(PriceChanged):
            self.place_at(now + timedelta(hours=2))
        self.assert_nothing_saved()

    def test_discount_still_running_at_the_order_is_applied(self):
        now = timezone.now()
        self.discount(20, ends_at=now + timedelta(hours=1))
        invoice, _reference = self.place_at(now + timedelta(minutes=30))
        self.assertEqual(invoice.total, 200000)