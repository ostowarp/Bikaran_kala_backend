from apps.catalog.exceptions import CatalogValidationError, ProductNotEditableError
from apps.catalog.products.variant_services import (
    DIMENSION_FIELDS,
    update_variant,
)
from apps.catalog.tests.products.test_variant_services import VariantTestBase
from apps.core.models import AuditLog

BAD_VALUES = [0, -1, 1.5, "5", True, 1_000_001]


class CreateVariantDimensionTests(VariantTestBase):
    def test_dimensions_default_to_null(self):
        variant = self.add(name="a")
        for field in DIMENSION_FIELDS:
            self.assertIsNone(getattr(variant, field))

    def test_create_with_all_dimensions(self):
        variant = self.add(
            name="a", weight_grams=350, length_mm=160, width_mm=75, height_mm=8
        )
        variant.refresh_from_db()
        self.assertEqual(variant.weight_grams, 350)
        self.assertEqual(variant.length_mm, 160)
        self.assertEqual(variant.width_mm, 75)
        self.assertEqual(variant.height_mm, 8)

    def test_create_rejects_bad_values(self):
        for value in BAD_VALUES:
            with self.subTest(value=value):
                with self.assertRaises(CatalogValidationError):
                    self.add(name="a", weight_grams=value)

    def test_create_rejects_over_max_for_each_field(self):
        for field, (_, maximum) in DIMENSION_FIELDS.items():
            with self.subTest(field=field):
                with self.assertRaises(CatalogValidationError):
                    self.add(name="a", **{field: maximum + 1})

    def test_create_accepts_max_values(self):
        limits = {field: maximum for field, (_, maximum) in DIMENSION_FIELDS.items()}
        variant = self.add(name="big", **limits)
        variant.refresh_from_db()
        for field, maximum in limits.items():
            self.assertEqual(getattr(variant, field), maximum)

    def test_failed_create_creates_nothing(self):
        before = self.product.variants.count()
        with self.assertRaises(CatalogValidationError):
            self.add(name="a", height_mm=0)
        self.assertEqual(self.product.variants.count(), before)

    def test_create_log_has_dimensions(self):
        self.add(name="a", weight_grams=350, length_mm=100)
        log = AuditLog.objects.filter(action="catalog.variant_created").latest("id")
        self.assertEqual(
            log.metadata["dimensions"], {"weight_grams": 350, "length_mm": 100}
        )

    def test_create_log_has_no_dimensions_key_when_none_given(self):
        self.add(name="a")
        log = AuditLog.objects.filter(action="catalog.variant_created").latest("id")
        self.assertNotIn("dimensions", log.metadata)


class UpdateVariantDimensionTests(VariantTestBase):
    def update(self, variant, **changes):
        return update_variant(
            actor=self.owner, store=self.store, variant=variant, **changes
        )

    def test_update_sets_dimensions(self):
        variant = self.add(name="a")
        self.update(variant, weight_grams=350, length_mm=160)
        variant.refresh_from_db()
        self.assertEqual(variant.weight_grams, 350)
        self.assertEqual(variant.length_mm, 160)
        self.assertIsNone(variant.width_mm)

    def test_update_null_clears_value(self):
        variant = self.add(name="a", weight_grams=350)
        self.update(variant, weight_grams=None)
        variant.refresh_from_db()
        self.assertIsNone(variant.weight_grams)

    def test_missing_key_keeps_value(self):
        variant = self.add(name="a", weight_grams=350)
        self.update(variant, name="b")
        variant.refresh_from_db()
        self.assertEqual(variant.weight_grams, 350)
        self.assertEqual(variant.name, "b")

    def test_update_rejects_bad_values(self):
        variant = self.add(name="a", weight_grams=350)
        for value in BAD_VALUES:
            with self.subTest(value=value):
                with self.assertRaises(CatalogValidationError):
                    self.update(variant, weight_grams=value)
        variant.refresh_from_db()
        self.assertEqual(variant.weight_grams, 350)

    def test_same_value_writes_no_log(self):
        variant = self.add(name="a")
        self.update(variant, weight_grams=350)
        count = AuditLog.objects.filter(action="catalog.variant_updated").count()
        self.update(variant, weight_grams=350)
        after = AuditLog.objects.filter(action="catalog.variant_updated").count()
        self.assertEqual(after, count)

    def test_update_log_lists_changed_fields(self):
        variant = self.add(name="a")
        self.update(variant, weight_grams=350)
        log = AuditLog.objects.filter(action="catalog.variant_updated").latest("id")
        self.assertEqual(log.metadata["changed"], {"weight_grams": [None, 350]})

    def test_seller_cannot_update_after_approval(self):
        variant = self.add(name="a")
        self.approve()
        with self.assertRaises(ProductNotEditableError):
            self.update(variant, weight_grams=350)

    def test_admin_can_update_after_approval(self):
        variant = self.add(name="a")
        self.approve()
        update_variant(
            actor=self.admin, store=None, variant=variant, weight_grams=350
        )
        variant.refresh_from_db()
        self.assertEqual(variant.weight_grams, 350)