"""Tests of the shipping fee and the parcels in a part cancel."""
from apps.invoices.models import InvoiceLineCancel
from apps.invoices.online.errors import ShipmentStarted
from apps.invoices.tests.test_online_cancel import Status
from apps.invoices.tests.test_online_partial_cancel import PartBase
from apps.pricing.models import TipaxShipment


class ShippingBase(PartBase):
    def parcel(self, invoice, store, status):
        return TipaxShipment.objects.create(
            invoice=invoice,
            store=store,
            status=status,
            secondary_trace_code=f"p-{invoice.pk}-{store.pk}-{status}",
            tracking_code="TRK-2",
            origin_latitude="35.7",
            origin_longitude="51.4",
        )

    def three_rows_order(self):
        third = self.offer(price="30000")
        self.put(third, 5)
        second, other = self.second_seller()
        rows = [
            self.item_row(),
            self.item_row(third, self.store, 1),
            self.item_row(second, other, 2),
        ]
        invoice, _ref = self.place(rows, total=310000)
        return invoice, other

    def own_lines(self, invoice, store):
        lines = invoice.lines.filter(seller_store=store)
        return list(lines.order_by("position"))

    def returned_for(self, invoice):
        return self.returns().filter(reference_id=str(invoice.pk))


class ShareTests(ShippingBase):
    def test_fee_sits_on_the_first_line_of_each_seller(self):
        invoice, other = self.three_rows_order()
        mine = self.own_lines(invoice, self.store)
        theirs = self.own_lines(invoice, other)
        self.assertEqual(len(mine), 2)
        self.assertGreater(mine[0].shipping_share, 0)
        self.assertEqual(mine[1].shipping_share, 0)
        self.assertEqual(len(theirs), 1)
        self.assertGreater(theirs[0].shipping_share, 0)

    def test_the_shares_add_up_to_the_shipping_total(self):
        invoice, _other = self.three_rows_order()
        invoice.refresh_from_db()
        lines = list(invoice.lines.all())
        shares = sum(line.shipping_share for line in lines)
        goods = sum(line.line_total for line in lines)
        self.assertGreater(invoice.shipping_total, 0)
        self.assertEqual(shares, invoice.shipping_total)
        self.assertEqual(goods + shares, invoice.total)


class PartFeeTests(ShippingBase):
    def test_the_fee_of_the_seller_goes_back(self):
        invoice, _second, _other = self.placed_two()
        self.store_cancel(invoice)
        line = self.line_of(invoice, self.store)
        record = InvoiceLineCancel.objects.get()
        paid = line.line_total + line.shipping_share
        self.assertGreater(line.shipping_share, 0)
        self.assertEqual(record.amount, paid)

    def test_with_many_lines_the_fee_goes_with_the_first(self):
        invoice, _other = self.three_rows_order()
        self.store_cancel(invoice)
        mine = self.own_lines(invoice, self.store)
        records = InvoiceLineCancel.objects.order_by("line__position")
        first = mine[0].line_total + mine[0].shipping_share
        amounts = [record.amount for record in records]
        self.assertEqual(amounts, [first, mine[1].line_total])

    def test_the_last_seller_gets_the_rest_with_his_fee(self):
        invoice, other = self.three_rows_order()
        self.store_cancel(invoice)
        paid = self.paid_of(invoice, self.store)
        with self.refund_mock() as refund:
            self.store_cancel(invoice, store=other)
        self.assertEqual(refund.call_args.args[1], invoice.total - paid)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, invoice.total)


class SellerParcelTests(ShippingBase):
    def test_parcel_of_the_other_seller_does_not_stop_it(self):
        for status in (Status.PENDING, Status.REGISTERED):
            with self.subTest(status=status):
                invoice, _second, other = self.placed_two()
                self.parcel(invoice, other, status)
                _result, refunded = self.store_cancel(invoice)
                self.assertTrue(refunded)
                invoice.refresh_from_db()
                paid = self.paid_of(invoice, self.store)
                self.assertEqual(invoice.refunded_total, paid)
                self.assertEqual(self.returned_for(invoice).count(), 1)

    def test_the_parcel_stops_only_its_own_seller(self):
        invoice, _second, other = self.placed_two()
        self.parcel(invoice, other, Status.REGISTERED)
        with self.assertRaises(ShipmentStarted):
            self.store_cancel(invoice, store=other)
        _result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)

    def test_the_parcel_of_any_seller_stops_the_buyer(self):
        for status in (Status.PENDING, Status.REGISTERED):
            with self.subTest(status=status):
                invoice, _second, other = self.placed_two()
                self.parcel(invoice, other, status)
                with self.assertRaises(ShipmentStarted):
                    self.cancel(invoice)
                invoice.refresh_from_db()
                self.assertEqual(invoice.status, "issued")
                self.assertEqual(invoice.refunded_total, 0)
                self.assertEqual(self.returned_for(invoice).count(), 0)