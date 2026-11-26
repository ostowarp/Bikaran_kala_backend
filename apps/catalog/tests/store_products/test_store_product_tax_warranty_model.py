from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.pricing.factories import make_tax_class

from .base import StoreProductTestBase


class StoreProductTaxWarrantyModelTests(StoreProductTestBase):
    def test_defaults(self):
        item = self.offer(self.red)
        item.refresh_from_db()
        self.assertIsNone(item.tax_class)
        self.assertEqual(item.warranty_days, 0)
        self.assertEqual(item.warranty_provider, "")

    def test_tax_class_can_be_set(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        item = self.offer(self.red, tax_class=tax_class)
        item.refresh_from_db()
        self.assertEqual(item.tax_class_id, tax_class.pk)

    def test_one_store_can_use_different_tax_classes(self):
        ten = make_tax_class(store=self.store, name="Ten percent")
        zero = make_tax_class(store=self.store, name="Exempt")
        first = self.offer(self.red, tax_class=ten)
        second = self.offer(self.blue, tax_class=zero)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.tax_class_id, ten.pk)
        self.assertEqual(second.tax_class_id, zero.pk)

    def test_two_products_can_share_one_tax_class(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        self.offer(self.red, tax_class=tax_class)
        self.offer(self.blue, tax_class=tax_class)
        self.assertEqual(tax_class.store_products.count(), 2)

    def test_warranty_is_stored_per_product(self):
        first = self.offer(
            self.red, warranty_days=7, warranty_provider="Maker Co"
        )
        second = self.offer(self.blue, warranty_days=20)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.warranty_days, 7)
        self.assertEqual(first.warranty_provider, "Maker Co")
        self.assertEqual(second.warranty_days, 20)
        self.assertEqual(second.warranty_provider, "")

    def test_max_warranty_days_is_accepted(self):
        item = self.offer(self.red, warranty_days=3650)
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 3650)

    def test_warranty_days_above_max_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.offer(self.red, warranty_days=3651)

    def test_used_tax_class_cannot_be_deleted(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        self.offer(self.red, tax_class=tax_class)
        with self.assertRaises(ProtectedError):
            tax_class.delete()