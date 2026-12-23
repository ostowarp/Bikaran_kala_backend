"""Tests of the gaps that the mutation run mut17 found.

The tax flag, the places of the warehouse, the goods of another
seller, the name of the payment event and the row lock of the order.
"""
from datetime import timedelta
from unittest import mock

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.catalog.models import StoreProduct
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockPlacement
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.online import placing, selectors
from apps.invoices.tests.test_online_place import PlaceBase
from apps.pricing.models import TaxClass, TaxRate


class TaxTests(PlaceBase):
    """Online prices include the tax: the total stays, the tax is split."""

    def tax_at(self, percent):
        """Put the goods in a tax class with this rate, in force now."""
        tax_class = TaxClass.objects.create(store=self.store, name="VAT")
        TaxRate.objects.create(
            tax_class=tax_class,
            rate_percent_in_store=percent,
            rate_percent_online=percent,
            effective_from=timezone.now() - timedelta(days=1),
            created_by=self.owner,
        )
        StoreProduct.objects.filter(
            store=self.store, variant=self.variant
        ).update(tax_class=tax_class)

    def test_tax_is_taken_out_of_the_price(self):
        self.tax_at(10)
        invoice, _reference = self.place([self.item_row(quantity=2)])
        self.assertEqual(invoice.total, 240000)
        self.assertEqual(invoice.subtotal, 181818)
        self.assertEqual(invoice.tax_total, 18182)
        self.assertEqual(invoice.lines.get().line_total, 200000)

    def test_preview_and_order_agree_on_the_tax(self):
        self.tax_at(10)
        _lines, totals = self.preview([self.item_row(quantity=2)])
        invoice, _reference = self.place(
            [self.item_row(quantity=2)], totals["total"]
        )
        self.assertEqual(invoice.tax_total, totals["tax_total"])
        self.assertEqual(invoice.total, totals["total"])


class PlacementTests(PlaceBase):
    """Goods an order takes leave the places of the warehouse too."""

    def test_placed_goods_are_taken_from_their_place(self):
        item = StockItem.objects.get(variant=self.variant, owner=self.store)
        place = make_location(self.warehouse, "A-1")
        StockPlacement.objects.create(
            stock_item=item, location=place, quantity=7
        )
        self.place([self.item_row(quantity=5)], 540000)
        self.assertEqual(self.left(), 5)
        placed = StockPlacement.objects.get(stock_item=item, location=place)
        self.assertEqual(placed.quantity, 5)


class OtherSellerStockTests(PlaceBase):
    """Goods one seller holds never serve the offer of another seller."""

    def test_first_seller_stock_does_not_serve_the_second(self):
        owner, other, _wh = self.other_seller()
        second = self.offer(store=other, owner=owner, price="50000")
        self.put(second, 5)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        self.assert_row(rows, 2)


class AuditNameTests(PlaceBase):
    """The name of the event is a contract; reports search for it."""

    def test_payment_event_has_its_documented_name(self):
        self.assertEqual(placing.PAID, "invoice.online_paid")
        self.place([self.item_row(quantity=2)])
        logs = AuditLog.objects.filter(action="invoice.online_paid")
        self.assertEqual(logs.count(), 1)


class LockTests(PlaceBase):
    """The order locks the rows the preview reads, in the same order."""

    def test_lock_reads_what_the_preview_reads(self):
        second = self.offer()
        _owner, other, other_wh = self.other_seller()
        closed = make_warehouse(self.store, name="Closed", is_active=False)
        late = make_warehouse(self.store, name="Late")
        empty = make_warehouse(self.store, name="Empty")
        self.put(second, 10, warehouse=closed)
        self.put(second, 0, warehouse=empty)
        self.put(second, 3, warehouse=late)
        self.put(second, 4)
        self.put(second, 6, warehouse=other_wh, owner=other)
        stores = {self.store.pk, other.pk}
        variants = {self.variant.pk, second.pk}
        listed = selectors.list_seller_stock(stores, variants)
        with transaction.atomic():
            locked = selectors.lock_seller_stock(stores, variants)
        self.assertEqual(len(listed), 4)
        self.assertEqual([i.pk for i in locked], [i.pk for i in listed])
        keys = [(i.warehouse_id, i.variant_id, i.owner_id) for i in locked]
        self.assertEqual(keys, sorted(keys))

    def test_lock_asks_the_database_for_update(self):
        with transaction.atomic(), CaptureQueriesContext(connection) as ctx:
            selectors.lock_seller_stock({self.store.pk}, {self.variant.pk})
        table = StockItem._meta.db_table
        stock_sql = [
            q["sql"] for q in ctx.captured_queries if table in q["sql"]
        ]
        self.assertEqual(len(stock_sql), 1)
        self.assertIn("FOR UPDATE", stock_sql[0])

    def test_order_uses_the_locking_selector(self):
        real = selectors.lock_seller_stock
        with mock.patch.object(
            placing.selectors, "lock_seller_stock", side_effect=real
        ) as spy:
            self.place([self.item_row(quantity=2)])
        spy.assert_called_once_with({self.store.pk}, {self.variant.pk})