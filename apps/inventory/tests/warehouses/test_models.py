from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.models import Warehouse


def make_warehouse(store=None, name="Main", **extra):
    values = {
        "province": "تهران",
        "city": "تهران",
        "address": "خیابان ولیعصر",
    }
    values.update(extra)
    return Warehouse.objects.create(store=store, name=name, **values)


class WarehouseBasicsTests(TestCase):
    def test_str_is_name(self):
        self.assertEqual(str(make_warehouse(name="Main")), "Main")

    def test_central_when_no_store(self):
        self.assertTrue(make_warehouse().is_central)

    def test_not_central_with_store(self):
        _owner, store = make_store()
        self.assertFalse(make_warehouse(store=store).is_central)


class WarehouseConstraintTests(TestCase):
    def assert_db_rejects(self, **kwargs):
        # atomic() inside assertRaises keeps the test transaction usable.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_warehouse(**kwargs)

    def test_same_name_twice_in_one_store_fails(self):
        _owner, store = make_store()
        make_warehouse(store=store, name="Main")
        self.assert_db_rejects(store=store, name="Main")

    def test_same_name_twice_in_central_fails(self):
        make_warehouse(name="Main")
        self.assert_db_rejects(name="Main")

    def test_store_and_central_can_share_a_name(self):
        _owner, store = make_store()
        make_warehouse(store=store, name="Main")
        make_warehouse(name="Main")
        self.assertEqual(Warehouse.objects.filter(name="Main").count(), 2)

    def test_two_defaults_in_one_store_fails(self):
        _owner, store = make_store()
        make_warehouse(store=store, name="A", is_default=True)
        self.assert_db_rejects(store=store, name="B", is_default=True)

    def test_two_defaults_in_central_fails(self):
        make_warehouse(name="A", is_default=True)
        self.assert_db_rejects(name="B", is_default=True)

    def test_default_and_non_default_can_coexist(self):
        _owner, store = make_store()
        make_warehouse(store=store, name="A", is_default=True)
        make_warehouse(store=store, name="B")
        self.assertEqual(Warehouse.objects.filter(store=store).count(), 2)

    def test_default_must_be_active(self):
        self.assert_db_rejects(name="X", is_default=True, is_active=False)

    def test_inactive_non_default_is_allowed(self):
        make_warehouse(name="X", is_active=False)
        self.assertFalse(Warehouse.objects.get(name="X").is_active)


class WarehouseFieldTests(TestCase):
    def test_full_clean_requires_province_city_address(self):
        warehouse = Warehouse(name="Main", province="", city="", address="")
        with self.assertRaises(ValidationError) as ctx:
            warehouse.full_clean(validate_constraints=False)
        self.assertEqual(
            set(ctx.exception.message_dict), {"province", "city", "address"}
        )

    def test_postal_code_is_optional(self):
        warehouse = Warehouse(
            name="Main",
            province="تهران",
            city="تهران",
            address="خیابان ولیعصر",
            postal_code="",
        )
        warehouse.full_clean(validate_constraints=False)


class WarehouseOrderingTests(TestCase):
    def test_default_comes_first(self):
        make_warehouse(name="b")
        make_warehouse(name="a")
        make_warehouse(name="c", is_default=True)
        names = list(Warehouse.objects.values_list("name", flat=True))
        self.assertEqual(names, ["c", "a", "b"])