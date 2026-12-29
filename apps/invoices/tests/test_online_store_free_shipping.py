"""Tests of the free shipping threshold of one seller store."""
from apps.invoices.tests.test_online_partial_shipping import ShippingBase
from apps.pricing.models import PlatformShippingSettings, StorePricingSettings


class StoreThresholdBase(ShippingBase):
    def rows(self):
        third = self.offer(price="30000")
        self.put(third, 5)
        second, other = self.second_seller()
        rows = [
            self.item_row(),
            self.item_row(third, self.store, 1),
            self.item_row(second, other, 2),
        ]
        return rows, other

    def store_threshold(self, store, value):
        StorePricingSettings.objects.update_or_create(
            store=store, defaults={"free_shipping_threshold_rial": value}
        )

    def platform_threshold(self, value):
        PlatformShippingSettings.objects.filter(pk=1).update(
            free_threshold_rial=value
        )

    def share_of(self, invoice, store):
        lines = invoice.lines.filter(seller_store=store)
        return sum(line.shipping_share for line in lines)

    def shares(self, invoice, other):
        return (
            self.share_of(invoice, self.store),
            self.share_of(invoice, other),
        )


class StoreThresholdTests(StoreThresholdBase):
    def test_the_threshold_of_a_seller_frees_his_package(self):
        rows, other = self.rows()
        self.store_threshold(self.store, 130000)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (0, 40000))
        invoice.refresh_from_db()
        self.assertEqual(invoice.shipping_total, 40000)

    def test_one_rial_below_the_threshold_pays(self):
        rows, other = self.rows()
        self.store_threshold(self.store, 130001)
        invoice, _ref = self.place(rows, total=310000)
        self.assertEqual(self.shares(invoice, other), (40000, 40000))

    def test_no_row_follows_the_platform(self):
        rows, other = self.rows()
        self.platform_threshold(130000)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (0, 40000))

    def test_a_row_without_value_follows_the_platform(self):
        rows, other = self.rows()
        self.platform_threshold(130000)
        self.store_threshold(self.store, None)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (0, 40000))

    def test_the_seller_beats_a_lower_platform_value(self):
        rows, other = self.rows()
        self.platform_threshold(100000)
        self.store_threshold(self.store, 500000)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (40000, 0))

    def test_the_seller_beats_a_higher_platform_value(self):
        rows, other = self.rows()
        self.platform_threshold(500000)
        self.store_threshold(self.store, 130000)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (0, 40000))

    def test_each_seller_has_his_own_value(self):
        rows, other = self.rows()
        self.store_threshold(self.store, 130001)
        self.store_threshold(other, 100000)
        invoice, _ref = self.place(rows, total=270000)
        self.assertEqual(self.shares(invoice, other), (40000, 0))

    def test_preview_totals_match_place_totals_with_store_threshold(self):
        rows, other = self.rows()
        self.store_threshold(self.store, 130000)
        lines, totals = self.preview(rows)
        self.assertEqual(totals["shipping_total"], 40000)
        self.assertEqual(totals["total"], 270000)
        invoice, _ref = self.place(rows, total=totals["total"])
        self.assertEqual(invoice.shipping_total, totals["shipping_total"])
        self.assertEqual(invoice.total, totals["total"])

    def test_preview_lines_shipping_share_matches_placed_shares(self):
        rows, other = self.rows()
        self.store_threshold(self.store, 130001)
        self.store_threshold(other, 100000)
        lines, totals = self.preview(rows)
        shares = [line.shipping_share for line in lines]
        self.assertEqual(shares, [40000, 0, 0])
        invoice, _ref = self.place(rows, total=totals["total"])
        placed = [line.shipping_share for line in invoice.lines.all()]
        self.assertEqual(placed, shares)