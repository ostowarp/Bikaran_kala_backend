from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.locations.rules import LocationRuleError
from apps.inventory.models import WarehouseLocation
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_location


class WarehouseLocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.other_wh = make_warehouse(store=cls.store, name="Second")

    def test_defaults(self):
        location = make_location(self.wh, "A-1")
        self.assertEqual(location.name, "")
        self.assertTrue(location.is_active)

    def test_code_and_key_are_built_on_create(self):
        location = make_location(self.wh, " a-03-2-b ")
        location.refresh_from_db()
        self.assertEqual(location.code, "A-03-2-B")
        self.assertEqual(location.code_key, "A-3-2-B")

    def test_code_is_not_rebuilt_on_later_save(self):
        location = make_location(self.wh, "A-03")
        location.name = "Shelf"
        location.save()
        location.refresh_from_db()
        self.assertEqual(location.code, "A-03")
        self.assertEqual(location.code_key, "A-3")
        self.assertEqual(location.name, "Shelf")

    def test_leading_zeros_clash_in_same_warehouse(self):
        make_location(self.wh, "A-03")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_location(self.wh, "A-3")

    def test_same_code_in_two_warehouses_is_allowed(self):
        make_location(self.wh, "A-03")
        make_location(self.other_wh, "A-03")
        self.assertEqual(WarehouseLocation.objects.count(), 2)

    def test_invalid_code_raises_rule_error(self):
        with self.assertRaises(LocationRuleError):
            make_location(self.wh, "A 03")
        self.assertEqual(WarehouseLocation.objects.count(), 0)

    def test_deleting_warehouse_with_location_is_protected(self):
        make_location(self.wh, "A-1")
        with self.assertRaises(ProtectedError):
            self.wh.delete()

    def test_empty_key_is_rejected_by_database(self):
        row = WarehouseLocation(warehouse=self.wh, code="A", code_key="")
        with self.assertRaises(IntegrityError), transaction.atomic():
            WarehouseLocation.objects.bulk_create([row])

    def test_duplicate_key_is_rejected_by_database(self):
        rows = [
            WarehouseLocation(warehouse=self.wh, code="A-03", code_key="A-3"),
            WarehouseLocation(warehouse=self.wh, code="A-3", code_key="A-3"),
        ]
        with self.assertRaises(IntegrityError), transaction.atomic():
            WarehouseLocation.objects.bulk_create(rows)

    def test_str_is_the_code(self):
        self.assertEqual(str(make_location(self.wh, "a-1")), "A-1")

    def test_ordering(self):
        make_location(self.other_wh, "A-0")
        make_location(self.wh, "B-1")
        make_location(self.wh, "A-2")
        make_location(self.wh, "A-1")
        rows = WarehouseLocation.objects.values_list("warehouse_id", "code")
        self.assertEqual(
            list(rows),
            [
                (self.wh.id, "A-1"),
                (self.wh.id, "A-2"),
                (self.wh.id, "B-1"),
                (self.other_wh.id, "A-0"),
            ],
        )