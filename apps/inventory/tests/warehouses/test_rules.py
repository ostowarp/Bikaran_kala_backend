from django.test import SimpleTestCase

from apps.inventory.warehouses.rules import (
    clean_warehouse_name,
    max_warehouses_for,
    missing_address_fields,
)


class CleanWarehouseNameTests(SimpleTestCase):
    def test_trims_edges(self):
        self.assertEqual(clean_warehouse_name("  انبار مرکزی  "), "انبار مرکزی")

    def test_collapses_inner_spaces(self):
        self.assertEqual(
            clean_warehouse_name("انبار     شمال\t\nتهران"), "انبار شمال تهران"
        )

    def test_empty_values_become_empty_string(self):
        for value in (None, "", "   ", "\n\t"):
            with self.subTest(value=value):
                self.assertEqual(clean_warehouse_name(value), "")

    def test_keeps_zero_width_non_joiner(self):
        name = "کارخانه\u200cنو"
        self.assertEqual(clean_warehouse_name(name), name)


class MaxWarehousesTests(SimpleTestCase):
    def test_store_limit_is_twenty(self):
        self.assertEqual(max_warehouses_for(object()), 20)

    def test_central_limit_is_fifty(self):
        self.assertEqual(max_warehouses_for(None), 50)


class MissingAddressFieldsTests(SimpleTestCase):
    def test_all_empty(self):
        self.assertEqual(
            missing_address_fields(province="", city="", address=""),
            ["province", "city", "address"],
        )

    def test_nothing_missing(self):
        self.assertEqual(
            missing_address_fields(
                province="تهران", city="تهران", address="خیابان ولیعصر"
            ),
            [],
        )

    def test_spaces_and_none_count_as_missing(self):
        self.assertEqual(
            missing_address_fields(province="   ", city="تهران", address=None),
            ["province", "address"],
        )

    def test_only_city_missing(self):
        self.assertEqual(
            missing_address_fields(province="تهران", city="", address="خیابان"),
            ["city"],
        )