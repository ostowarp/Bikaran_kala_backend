from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.locations import services
from apps.inventory.models import Warehouse, WarehouseLocation
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_location


class LocationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")

    def create(self, code="A-03", name=""):
        return services.create_location(
            actor=self.owner, warehouse=self.wh, code=code, name=name
        )

    def set_active(self, row, value):
        return services.set_location_active(
            actor=self.owner, location=row, is_active=value
        )

    def events(self):
        return AuditLog.objects.filter(
            action__startswith="warehouse_location."
        )

    def test_create_normalizes_and_logs_for_the_correct_store(self):
        other = make_warehouse(store=self.store, name="Other")
        make_location(other, "A-3")
        with patch.object(
            services, "log_event", wraps=services.log_event
        ) as write:
            row = self.create(" a-03 ", " Shelf ")
        row.refresh_from_db()
        self.assertEqual((row.code, row.code_key, row.name),
                         ("A-03", "A-3", "Shelf"))
        write.assert_called_once_with(
            action="warehouse_location.created",
            actor=self.owner,
            store=self.store,
            target=row,
            metadata={"warehouse_id": self.wh.pk},
        )
        event = self.events().get()
        self.assertEqual(event.action, "warehouse_location.created")
        self.assertEqual(event.store_id, self.store.pk)
        self.assertEqual(event.target_type, row._meta.label_lower)
        self.assertEqual(event.target_id, str(row.pk))

    def assert_duplicate_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            self.create("A-3")
        self.assertIn("code", caught.exception.detail)
        self.assertEqual(WarehouseLocation.objects.count(), 1)
        self.assertFalse(self.events().exists())

    def test_equivalent_code_is_rejected(self):
        make_location(self.wh, "A-03")
        self.assert_duplicate_rejected()

    def test_database_conflict_has_the_same_field_error(self):
        make_location(self.wh, "A-03")
        with patch.object(services, "_assert_key_free"):
            self.assert_duplicate_rejected()

    def test_unrelated_integrity_error_is_not_reported_as_duplicate(self):
        with patch.object(
            WarehouseLocation.objects, "create", side_effect=IntegrityError
        ):
            with self.assertRaises(IntegrityError):
                self.create()
        self.assertFalse(self.events().exists())

    def test_invalid_code_or_name_writes_nothing(self):
        cases = (
            ("A 03", "", "code"),
            ("A", "x" * 101, "name"),
            ("A", None, "name"),
        )
        for code, name, field in cases:
            with self.subTest(code=code, name=name):
                with self.assertRaises(ValidationError) as caught:
                    self.create(code, name)
                self.assertIn(field, caught.exception.detail)
        self.assertFalse(WarehouseLocation.objects.exists())
        self.assertFalse(self.events().exists())

    def test_rename_changes_only_name_and_noop_does_not_save_or_log(self):
        row = make_location(self.wh, "A-03")
        row.code = "B-99"
        first = services.rename_location(
            actor=self.owner, location=row, name="Shelf"
        )
        again = services.rename_location(
            actor=self.owner, location=row, name=" Shelf "
        )
        row.refresh_from_db()
        self.assertEqual(row.name, "Shelf")
        self.assertEqual((row.code, row.code_key), ("A-03", "A-3"))
        self.assertEqual(again.updated_at, first.updated_at)
        self.assertEqual(self.events().get().action,
                         "warehouse_location.renamed")

    def test_only_real_state_changes_are_logged(self):
        row = make_location(self.wh)
        for value in (True, False, False, True, True):
            self.set_active(row, value)
            row.refresh_from_db()
            self.assertEqual(row.is_active, value)
        self.assertCountEqual(
            self.events().values_list("action", flat=True),
            ["warehouse_location.deactivated", "warehouse_location.activated"],
        )

    def test_inactive_warehouse_uses_its_current_database_state(self):
        row = make_location(self.wh)
        Warehouse.objects.filter(pk=self.wh.pk).update(
            is_default=False, is_active=False
        )
        with self.assertRaises(ValidationError) as caught:
            self.create("B-1")
        self.assertIn("warehouse", caught.exception.detail)

        services.rename_location(actor=self.owner, location=row, name="Old")
        self.set_active(row, False)
        with self.assertRaises(ValidationError) as caught:
            self.set_active(row, True)
        self.assertIn("warehouse", caught.exception.detail)
        row.refresh_from_db()
        self.assertEqual(row.name, "Old")
        self.assertFalse(row.is_active)
        self.assertCountEqual(
            self.events().values_list("action", flat=True),
            ["warehouse_location.renamed", "warehouse_location.deactivated"],
        )

    def test_central_warehouse_is_not_a_seller_write_target(self):
        central = make_warehouse(name="Central")
        with self.assertRaises(ValidationError) as caught:
            services.create_location(
                actor=self.owner, warehouse=central, code="C-1"
            )
        self.assertIn("warehouse", caught.exception.detail)
        self.assertFalse(central.locations.exists())
        self.assertFalse(self.events().exists())

    def test_audit_failure_rolls_back_creation(self):
        with patch.object(services, "log_event", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.create()
        self.assertFalse(WarehouseLocation.objects.exists())