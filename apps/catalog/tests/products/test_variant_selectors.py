from django.test import TestCase

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import make_product, make_variant
from apps.catalog.products.variant_selectors import get_variant_for_admin


class GetVariantForAdminTests(TestCase):
    def test_returns_variant(self):
        product = make_product(name="Alpha")
        variant = make_variant(product, name="Red")
        found = get_variant_for_admin(variant.pk)
        self.assertEqual(found.pk, variant.pk)

    def test_loads_product_without_extra_query(self):
        product = make_product(name="Alpha")
        variant = make_variant(product, name="Red")
        found = get_variant_for_admin(variant.pk)
        with self.assertNumQueries(0):
            self.assertEqual(found.product.name, "Alpha")

    def test_missing_variant_raises_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            get_variant_for_admin(999999)