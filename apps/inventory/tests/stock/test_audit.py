from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.stock.services import adjust_stock, platform_adjust_stock
from apps.inventory.tests.stock.base import make_stock_variant, make_store_product
from apps.inventory.tests.warehouses.base import make_warehouse


class StockLogTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.wh = make_warehouse(store=self.store)
        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.owner)

    def adjust(self, change):
        return adjust_stock(
            actor=self.owner, store=self.store, warehouse=self.wh,
            variant=self.variant, change=change,
        )

    def test_opening_is_logged(self):
        movement = self.adjust("10")
        log = AuditLog.objects.get(action="stock.opening")
        self.assertEqual(log.target_type, "inventory.stockitem")
        self.assertEqual(str(log.target_id), str(movement.stock_item_id))
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["change"], "10.000")
        self.assertEqual(log.metadata["quantity_after"], "10.000")
        self.assertEqual(log.metadata["warehouse_id"], self.wh.pk)
        self.assertEqual(log.metadata["variant_id"], self.variant.pk)
        self.assertEqual(log.metadata["owner_store_id"], self.store.pk)

    def test_second_adjust_is_logged_as_adjusted(self):
        self.adjust("10")
        self.adjust("-4")
        log = AuditLog.objects.get(action="stock.adjusted")
        self.assertEqual(log.metadata["change"], "-4.000")
        self.assertEqual(log.metadata["quantity_after"], "6.000")

    def test_platform_adjust_on_platform_row_has_no_store(self):
        central = make_warehouse(name="Central")
        platform_adjust_stock(
            actor=make_user(), owner=None, warehouse=central,
            variant=self.variant, change="3", reason="ثبت اولیه کالا",
        )
        log = AuditLog.objects.get(action="stock.platform_adjusted")
        self.assertIsNone(log.store_id)
        self.assertIsNone(log.metadata["owner_store_id"])

    def test_failed_adjust_writes_no_log(self):
        with self.assertRaises(ValidationError):
            self.adjust("-1")
        self.assertFalse(AuditLog.objects.filter(action__startswith="stock.").exists())