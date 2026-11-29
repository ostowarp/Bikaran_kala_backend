from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.stores.models import BusinessCategory


class BusinessCategoryModelTests(TestCase):
    def test_seed_created_known_categories(self):
        slugs = set(BusinessCategory.objects.values_list("slug", flat=True))
        self.assertIn("grocery", slugs)
        self.assertIn("clothing", slugs)
        self.assertIn("other", slugs)
        self.assertGreaterEqual(len(slugs), 14)

    def test_seeded_rows_are_active(self):
        self.assertFalse(BusinessCategory.objects.filter(is_active=False).exists())

    def test_default_ordering_is_by_sort_order(self):
        orders = list(BusinessCategory.objects.values_list("sort_order", flat=True))
        self.assertEqual(orders, sorted(orders))
        last = BusinessCategory.objects.last()
        self.assertEqual(last.slug, "other")

    def test_str_returns_name(self):
        row = BusinessCategory.objects.get(slug="clothing")
        self.assertEqual(str(row), row.name)

    def test_name_must_be_unique(self):
        existing = BusinessCategory.objects.get(slug="clothing")
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                BusinessCategory.objects.create(name=existing.name, slug="clothing-2")

    def test_slug_must_be_unique(self):
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                BusinessCategory.objects.create(name="پوشاک ورزشی", slug="clothing")

    def test_new_row_defaults(self):
        row = BusinessCategory.objects.create(name="گل و گیاه", slug="flowers")
        self.assertTrue(row.is_active)
        self.assertEqual(row.sort_order, 0)
