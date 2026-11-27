from django.test import TestCase

from apps.catalog.products.variant_input_serializers import (
    VariantCreateSerializer,
    VariantUpdateSerializer,
)
from apps.catalog.products.variant_services import DIMENSION_FIELDS

BAD_VALUES = [0, -1, 1.5, "abc", True, 1_000_001]


class CreateSerializerDimensionTests(TestCase):
    def test_absent_dimensions_default_to_none(self):
        serializer = VariantCreateSerializer(data={"name": "a"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        for field in DIMENSION_FIELDS:
            self.assertIsNone(serializer.validated_data[field])

    def test_accepts_values(self):
        data = {"name": "a", "weight_grams": 350, "length_mm": 160}
        serializer = VariantCreateSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["weight_grams"], 350)
        self.assertEqual(serializer.validated_data["length_mm"], 160)

    def test_dimensions_alone_do_not_replace_name_or_options(self):
        serializer = VariantCreateSerializer(data={"weight_grams": 350})
        self.assertFalse(serializer.is_valid())

    def test_rejects_bad_values(self):
        for value in BAD_VALUES:
            with self.subTest(value=value):
                serializer = VariantCreateSerializer(
                    data={"name": "a", "weight_grams": value}
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("weight_grams", serializer.errors)

    def test_null_is_accepted(self):
        serializer = VariantCreateSerializer(data={"name": "a", "width_mm": None})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIsNone(serializer.validated_data["width_mm"])


class UpdateSerializerDimensionTests(TestCase):
    def test_absent_keys_are_not_in_validated_data(self):
        serializer = VariantUpdateSerializer(data={"name": "a"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        for field in DIMENSION_FIELDS:
            self.assertNotIn(field, serializer.validated_data)

    def test_null_stays_in_validated_data(self):
        serializer = VariantUpdateSerializer(
            data={"weight_grams": None}, partial=True
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIn("weight_grams", serializer.validated_data)
        self.assertIsNone(serializer.validated_data["weight_grams"])

    def test_accepts_values(self):
        serializer = VariantUpdateSerializer(
            data={"height_mm": 8, "weight_grams": 350}, partial=True
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["height_mm"], 8)

    def test_rejects_bad_values(self):
        for value in BAD_VALUES:
            with self.subTest(value=value):
                serializer = VariantUpdateSerializer(
                    data={"weight_grams": value}, partial=True
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("weight_grams", serializer.errors)

    def test_rejects_over_max_for_each_field(self):
        for field, (_, maximum) in DIMENSION_FIELDS.items():
            with self.subTest(field=field):
                serializer = VariantUpdateSerializer(
                    data={field: maximum + 1}, partial=True
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors)