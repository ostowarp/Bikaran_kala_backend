"""Tests of the free shipping threshold of one seller with many lines."""
from apps.invoices.tests.test_online_partial_cancel import PartBase
from apps.pricing.models import PlatformShippingSettings


class SellerValueTests(PartBase):
    def many_rows(self, threshold):
        PlatformShippingSettings.objects.filter(pk=1).update(
            free_threshold_rial=threshold
        )
        third = self.offer(price="30000")
        self.put(third, 5)
        second, other = self.second_seller()
        rows = [
            self.item_row(),
            self.item_row(third, self.store, 1),
            self.item_row(second, other, 2),
        ]
        return rows, other

    def share_of(self, invoice, store):
        lines = invoice.lines.filter(seller_store=store)
        return sum(line.shipping_share for line in lines)

    def test_the_lines_of_a_seller_add_up_to_the_threshold(self):
        rows, other = self.many_rows(130000)
        invoice, _ref = self.place(rows, total=270000)
        invoice.refresh_from_db()
        self.assertEqual(self.share_of(invoice, self.store), 0)
        self.assertEqual(self.share_of(invoice, other), 40000)
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.total, 270000)

    def test_one_rial_below_the_threshold_pays_for_shipping(self):
        rows, other = self.many_rows(130001)
        invoice, _ref = self.place(rows, total=310000)
        invoice.refresh_from_db()
        self.assertEqual(self.share_of(invoice, self.store), 40000)
        self.assertEqual(self.share_of(invoice, other), 40000)
        self.assertEqual(invoice.shipping_total, 80000)