from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.catalog.factories import (
    make_attribute,
    make_barcode,
    make_option,
    make_product,
    make_variant,
)
from apps.catalog.models import (
    Attribute,
    Barcode,
    CatalogProduct,
    ProductSpecValue,
    VariantBarcode,
    VariantOptionValue,
)


class CatalogProductModelTests(TestCase):
    def test_defaults(self):
        product = make_product()
        self.assertEqual(product.status, CatalogProduct.Status.DRAFT)
        self.assertTrue(product.is_active)
        self.assertIsNone(product.brand)
        self.assertIsNone(product.category)
        self.assertIsNone(product.unit)
        self.assertIsNone(product.created_by_store)

    def test_duplicate_names_allowed(self):
        make_product(name="شیر کم‌چرب")
        make_product(name="شیر کم‌چرب")
        self.assertEqual(CatalogProduct.objects.filter(name="شیر کم‌چرب").count(), 2)


class ProductVariantModelTests(TestCase):
    def test_second_default_variant_rejected(self):
        product = make_product()
        make_variant(product, is_default=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_variant(product, is_default=True)

    def test_each_product_has_own_default(self):
        make_variant(make_product(), is_default=True)
        make_variant(make_product(), is_default=True)

    def test_many_non_default_variants_allowed(self):
        product = make_product()
        make_variant(product, name="قرمز")
        make_variant(product, name="آبی")
        make_variant(product, name="سبز")
        self.assertEqual(product.variants.count(), 3)


class VariantOptionValueModelTests(TestCase):
    def setUp(self):
        self.variant = make_variant(make_product(), is_default=True)
        self.color = make_attribute(Attribute.ValueType.COLOR)
        self.red = make_option(self.color)
        self.blue = make_option(self.color)

    def test_two_values_for_same_attribute_rejected(self):
        VariantOptionValue.objects.create(
            variant=self.variant, attribute=self.color, option=self.red
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            VariantOptionValue.objects.create(
                variant=self.variant, attribute=self.color, option=self.blue
            )

    def test_values_for_different_attributes_allowed(self):
        memory = make_attribute(Attribute.ValueType.SELECT)
        gb128 = make_option(memory)
        VariantOptionValue.objects.create(
            variant=self.variant, attribute=self.color, option=self.red
        )
        VariantOptionValue.objects.create(
            variant=self.variant, attribute=memory, option=gb128
        )
        self.assertEqual(self.variant.option_values.count(), 2)


class ProductSpecValueModelTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.number = make_attribute(Attribute.ValueType.NUMBER)

    def test_row_without_value_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductSpecValue.objects.create(product=self.product, attribute=self.number)

    def test_row_with_two_values_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductSpecValue.objects.create(
                product=self.product,
                attribute=self.number,
                value_number=6.5,
                value_text="شش و نیم",
            )

    def test_false_boolean_is_a_value(self):
        flag = make_attribute(Attribute.ValueType.BOOLEAN)
        spec = ProductSpecValue.objects.create(
            product=self.product, attribute=flag, value_boolean=False
        )
        self.assertIs(spec.value_boolean, False)

    def test_multi_select_two_options_allowed(self):
        multi = make_attribute(Attribute.ValueType.MULTI_SELECT)
        first = make_option(multi)
        second = make_option(multi)
        ProductSpecValue.objects.create(product=self.product, attribute=multi, option=first)
        ProductSpecValue.objects.create(product=self.product, attribute=multi, option=second)
        self.assertEqual(self.product.spec_values.count(), 2)

    def test_same_option_twice_rejected(self):
        multi = make_attribute(Attribute.ValueType.MULTI_SELECT)
        option = make_option(multi)
        ProductSpecValue.objects.create(product=self.product, attribute=multi, option=option)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductSpecValue.objects.create(
                product=self.product, attribute=multi, option=option
            )

    def test_two_plain_rows_for_same_attribute_rejected(self):
        ProductSpecValue.objects.create(
            product=self.product, attribute=self.number, value_number=6.5
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductSpecValue.objects.create(
                product=self.product, attribute=self.number, value_number=7
            )


class BarcodeModelTests(TestCase):
    def test_same_code_for_two_products_rejected(self):
        make_barcode(make_product(), code="6260000000001")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_barcode(make_product(), code="6260000000001")

    def test_product_with_barcode_cannot_be_deleted(self):
        product = make_product()
        make_barcode(product)
        with self.assertRaises(ProtectedError):
            product.delete()


class VariantBarcodeModelTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.variant = make_variant(self.product, is_default=True)
        self.barcode = make_barcode(self.product)

    def test_same_pair_twice_rejected(self):
        VariantBarcode.objects.create(variant=self.variant, barcode=self.barcode)
        with self.assertRaises(IntegrityError), transaction.atomic():
            VariantBarcode.objects.create(variant=self.variant, barcode=self.barcode)

    def test_two_primary_barcodes_rejected(self):
        other = make_barcode(self.product)
        VariantBarcode.objects.create(
            variant=self.variant, barcode=self.barcode, is_primary=True
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            VariantBarcode.objects.create(
                variant=self.variant, barcode=other, is_primary=True
            )

    def test_two_variants_share_one_barcode(self):
        second = make_variant(self.product, name="آبی")
        VariantBarcode.objects.create(variant=self.variant, barcode=self.barcode)
        VariantBarcode.objects.create(variant=second, barcode=self.barcode)
        self.assertEqual(self.barcode.variant_links.count(), 2)

    def test_deleting_variant_keeps_barcode(self):
        VariantBarcode.objects.create(variant=self.variant, barcode=self.barcode)
        self.variant.delete()
        self.assertFalse(VariantBarcode.objects.exists())
        self.assertTrue(Barcode.objects.filter(pk=self.barcode.pk).exists())