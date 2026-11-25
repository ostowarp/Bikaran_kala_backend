from django.test import TestCase

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import make_barcode, make_product
from apps.catalog.products.barcode_selectors import get_barcode_for_admin


class GetBarcodeForAdminTests(TestCase):
    def test_returns_barcode(self):
        product = make_product()
        barcode = make_barcode(product)
        self.assertEqual(get_barcode_for_admin(barcode.pk), barcode)

    def test_product_is_loaded_without_extra_query(self):
        product = make_product()
        barcode = make_barcode(product)
        found = get_barcode_for_admin(barcode.pk)
        with self.assertNumQueries(0):
            self.assertEqual(found.product.pk, product.pk)

    def test_unknown_id_raises_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            get_barcode_for_admin(999999)