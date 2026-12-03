from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.inventory.models import Warehouse
from apps.inventory.warehouses import services

from .base import ADDRESS, fill_warehouses, make_warehouse


def create(actor, store, name="Main", **over):
    return services.create_warehouse(
        actor=actor, store=store, name=name, **{**ADDRESS, **over}
    )


def update(actor, warehouse, **changes):
    return services.update_warehouse(
        actor=actor, warehouse=warehouse, changes=changes
    )


class CreateWarehouseTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def assert_fails_with(self, keys, func, *args, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(*args, **kwargs)
        self.assertEqual(set(ctx.exception.detail), set(keys))

    def test_first_warehouse_is_default(self):
        warehouse = create(self.owner, self.store)
        self.assertTrue(warehouse.is_default)
        self.assertTrue(warehouse.is_active)

    def test_second_warehouse_is_not_default(self):
        create(self.owner, self.store, "A")
        self.assertFalse(create(self.owner, self.store, "B").is_default)

    def test_belongs_to_store(self):
        self.assertEqual(create(self.owner, self.store).store, self.store)

    def test_central_warehouse_has_no_store(self):
        self.assertIsNone(create(self.owner, None).store_id)

    def test_first_central_is_default_even_if_store_has_one(self):
        create(self.owner, self.store)
        self.assertTrue(create(self.owner, None).is_default)

    def test_name_is_cleaned(self):
        warehouse = create(self.owner, self.store, "  انبار   مرکز\u064a ")
        self.assertEqual(warehouse.name, "انبار مرکزی")

    def test_postal_code_digits_are_converted(self):
        warehouse = create(self.owner, self.store, postal_code="۱۲۳۴۵۶۷۸۹۰")
        self.assertEqual(warehouse.postal_code, "1234567890")

    def test_empty_required_fields_fail(self):
        self.assert_fails_with(
            {"name", "province", "city", "address"},
            create,
            self.owner,
            self.store,
            "  ",
            province="",
            city=" ",
            address="",
        )

    def test_invalid_postal_code_fails(self):
        self.assert_fails_with(
            {"postal_code"}, create, self.owner, self.store, postal_code="123"
        )

    def test_too_long_name_fails(self):
        self.assert_fails_with({"name"}, create, self.owner, self.store, "x" * 101)

    def test_duplicate_name_in_same_store_fails(self):
        create(self.owner, self.store, "Main")
        self.assert_fails_with({"name"}, create, self.owner, self.store, "Main")

    def test_duplicate_name_in_central_fails(self):
        create(self.owner, None, "Main")
        self.assert_fails_with({"name"}, create, self.owner, None, "Main")

    def test_same_name_in_other_store_is_allowed(self):
        _other_owner, other = make_store()
        create(self.owner, self.store, "Main")
        create(self.owner, other, "Main")
        self.assertEqual(Warehouse.objects.filter(name="Main").count(), 2)

    def test_store_limit_is_twenty(self):
        fill_warehouses(self.store, 20)
        self.assert_fails_with(
            {"non_field_errors"}, create, self.owner, self.store, "Extra"
        )
        create(self.owner, None, "Central")

    def test_central_limit_is_fifty(self):
        fill_warehouses(None, 50)
        self.assert_fails_with({"non_field_errors"}, create, self.owner, None, "Extra")
        create(self.owner, self.store, "Mine")


class UpdateWarehouseTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.warehouse = make_warehouse(self.store, "Main", postal_code="1234567890")

    def assert_fails_with(self, keys, **changes):
        with self.assertRaises(ValidationError) as ctx:
            update(self.owner, self.warehouse, **changes)
        self.assertEqual(set(ctx.exception.detail), set(keys))

    def test_updates_name_only(self):
        updated = update(self.owner, self.warehouse, name="New")
        self.assertEqual(updated.name, "New")
        stored = Warehouse.objects.get(pk=self.warehouse.pk)
        self.assertEqual((stored.name, stored.city), ("New", "تهران"))

    def test_updates_address_fields(self):
        update(self.owner, self.warehouse, city="کرج", address="بلوار")
        stored = Warehouse.objects.get(pk=self.warehouse.pk)
        self.assertEqual((stored.city, stored.address), ("کرج", "بلوار"))

    def test_empty_changes_do_nothing(self):
        before = Warehouse.objects.get(pk=self.warehouse.pk)
        update(self.owner, self.warehouse)
        after = Warehouse.objects.get(pk=self.warehouse.pk)
        self.assertEqual(before.updated_at, after.updated_at)

    def test_same_values_do_nothing(self):
        before = Warehouse.objects.get(pk=self.warehouse.pk)
        update(self.owner, self.warehouse, name="Main", city="تهران")
        after = Warehouse.objects.get(pk=self.warehouse.pk)
        self.assertEqual(before.updated_at, after.updated_at)

    def test_blank_required_field_fails(self):
        self.assert_fails_with({"city"}, city="  ")

    def test_postal_code_can_be_cleared(self):
        update(self.owner, self.warehouse, postal_code="")
        self.assertEqual(Warehouse.objects.get(pk=self.warehouse.pk).postal_code, "")

    def test_duplicate_name_fails(self):
        make_warehouse(self.store, "Other")
        self.assert_fails_with({"name"}, name="Other")

    def test_duplicate_name_fails_in_central(self):
        make_warehouse(None, "A")
        central = make_warehouse(None, "B")
        with self.assertRaises(ValidationError) as ctx:
            update(self.owner, central, name="A")
        self.assertEqual(set(ctx.exception.detail), {"name"})

    def test_unknown_field_raises(self):
        with self.assertRaises(ValueError):
            update(self.owner, self.warehouse, is_default=True)


class ActiveWarehouseTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.default = make_warehouse(self.store, "A", is_default=True)
        self.other = make_warehouse(self.store, "B")

    def test_deactivate_non_default(self):
        result = services.deactivate_warehouse(actor=self.owner, warehouse=self.other)
        self.assertFalse(result.is_active)
        self.assertFalse(Warehouse.objects.get(pk=self.other.pk).is_active)

    def test_activate_again(self):
        services.deactivate_warehouse(actor=self.owner, warehouse=self.other)
        result = services.activate_warehouse(actor=self.owner, warehouse=self.other)
        self.assertTrue(result.is_active)

    def test_deactivate_default_fails(self):
        with self.assertRaises(ValidationError) as ctx:
            services.deactivate_warehouse(actor=self.owner, warehouse=self.default)
        self.assertEqual(set(ctx.exception.detail), {"warehouse"})
        self.assertTrue(Warehouse.objects.get(pk=self.default.pk).is_active)

    def test_deactivate_already_inactive_does_nothing(self):
        off = make_warehouse(self.store, "Off", is_active=False)
        before = Warehouse.objects.get(pk=off.pk).updated_at
        services.deactivate_warehouse(actor=self.owner, warehouse=off)
        self.assertEqual(Warehouse.objects.get(pk=off.pk).updated_at, before)

    def test_activate_already_active_does_nothing(self):
        before = Warehouse.objects.get(pk=self.other.pk).updated_at
        services.activate_warehouse(actor=self.owner, warehouse=self.other)
        self.assertEqual(Warehouse.objects.get(pk=self.other.pk).updated_at, before)


class DefaultWarehouseTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.default = make_warehouse(self.store, "A", is_default=True)
        self.other = make_warehouse(self.store, "B")

    def test_default_moves(self):
        result = services.set_default_warehouse(actor=self.owner, warehouse=self.other)
        self.assertTrue(result.is_default)
        self.assertFalse(Warehouse.objects.get(pk=self.default.pk).is_default)

    def test_already_default_does_nothing(self):
        before = Warehouse.objects.get(pk=self.default.pk).updated_at
        services.set_default_warehouse(actor=self.owner, warehouse=self.default)
        self.assertEqual(Warehouse.objects.get(pk=self.default.pk).updated_at, before)

    def test_inactive_cannot_be_default(self):
        off = make_warehouse(self.store, "C", is_active=False)
        with self.assertRaises(ValidationError) as ctx:
            services.set_default_warehouse(actor=self.owner, warehouse=off)
        self.assertEqual(set(ctx.exception.detail), {"warehouse"})

    def test_central_default_does_not_touch_store_default(self):
        first = make_warehouse(None, "C1", is_default=True)
        second = make_warehouse(None, "C2")
        services.set_default_warehouse(actor=self.owner, warehouse=second)
        self.assertTrue(Warehouse.objects.get(pk=second.pk).is_default)
        self.assertFalse(Warehouse.objects.get(pk=first.pk).is_default)
        self.assertTrue(Warehouse.objects.get(pk=self.default.pk).is_default)

    def test_old_default_can_be_deactivated_after_move(self):
        services.set_default_warehouse(actor=self.owner, warehouse=self.other)
        result = services.deactivate_warehouse(actor=self.owner, warehouse=self.default)
        self.assertFalse(result.is_active)