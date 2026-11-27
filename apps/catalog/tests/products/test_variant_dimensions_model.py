"""
تست فیلدها و قیدهای وزن و ابعاد در مدل ProductVariant.
"""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.catalog.factories import make_product
from apps.catalog.models import ProductVariant


class ProductVariantDimensionsModelTests(TestCase):
    def setUp(self):
        self.product = make_product()

    def _make_variant(self, **kwargs):
        return ProductVariant.objects.create(
            product=self.product, name="نسخه تست", **kwargs
        )

    def test_defaults_are_null(self):
        variant = self._make_variant()
        self.assertIsNone(variant.weight_grams)
        self.assertIsNone(variant.length_mm)
        self.assertIsNone(variant.width_mm)
        self.assertIsNone(variant.height_mm)

    def test_valid_values_pass_full_clean(self):
        variant = self._make_variant(
            weight_grams=250,
            length_mm=150,
            width_mm=75,
            height_mm=10,
        )
        variant.full_clean()

    def test_boundary_values_pass_full_clean(self):
        variant = self._make_variant(
            weight_grams=1_000_000,
            length_mm=1,
            width_mm=100_000,
            height_mm=1,
        )
        variant.full_clean()

    def test_zero_weight_fails_validation_and_db_constraint(self):
        variant = ProductVariant(
            product=self.product, name="وزن صفر", weight_grams=0
        )
        with self.assertRaises(ValidationError):
            variant.full_clean()
        with self.assertRaises(IntegrityError):
            variant.save()

    def test_over_max_weight_fails_db_constraint(self):
        with self.assertRaises(IntegrityError):
            self._make_variant(weight_grams=1_000_001)

    def test_zero_dimension_fails_db_constraint(self):
        for field in ("length_mm", "width_mm", "height_mm"):
            with self.subTest(field=field):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self._make_variant(**{field: 0})

    def test_over_max_dimension_fails_db_constraint(self):
        for field in ("length_mm", "width_mm", "height_mm"):
            with self.subTest(field=field):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self._make_variant(**{field: 100_001})

    def test_partial_dimensions_are_allowed(self):
        variant = self._make_variant(weight_grams=500, length_mm=200)
        variant.full_clean()
        self.assertIsNone(variant.width_mm)
        self.assertIsNone(variant.height_mm)