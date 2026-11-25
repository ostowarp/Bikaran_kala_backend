from django.test import SimpleTestCase, TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.exceptions import (
    BarcodeAlreadyUsedError,
    BarcodeBelongsToOtherProductError,
    CatalogValidationError,
    ProductNotEditableError,
)
from apps.catalog.models import Barcode, CatalogProduct, VariantBarcode
from apps.catalog.products.barcode_services import (
    add_barcode,
    link_barcode,
    normalize_barcode,
    remove_barcode,
    unlink_barcode,
)
from apps.catalog.products.services import create_product
from apps.catalog.products.variant_services import create_variant
from apps.core.models import AuditLog

CODE_A = "6260000000011"
CODE_B = "6260000000028"


def to_digits(text, zero):
    """رقم‌های لاتین را به رقم‌های فارسی یا عربی تبدیل می‌کند."""
    return "".join(chr(zero + int(digit)) for digit in text)


class NormalizeBarcodeTests(SimpleTestCase):
    def test_persian_digits(self):
        self.assertEqual(normalize_barcode(to_digits(CODE_A, 0x06F0)), CODE_A)

    def test_arabic_digits(self):
        self.assertEqual(normalize_barcode(to_digits(CODE_A, 0x0660)), CODE_A)

    def test_spaces_removed(self):
        self.assertEqual(normalize_barcode(" 6260 0000 00011 "), CODE_A)

    def test_letters_rejected(self):
        with self.assertRaises(CatalogValidationError):
            normalize_barcode("62600000A0011")

    def test_too_short_rejected(self):
        with self.assertRaises(CatalogValidationError):
            normalize_barcode("1234567")

    def test_too_long_rejected(self):
        with self.assertRaises(CatalogValidationError):
            normalize_barcode("123456789012345")


class BarcodeTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.admin = make_user()
        self.product = self.new_product("گوشی")
        self.default = self.product.variants.get(is_default=True)

    def new_product(self, name):
        return create_product(actor=self.owner, store=self.store, name=name)

    def new_variant(self):
        return create_variant(actor=self.owner, store=self.store, product=self.product)

    def add(self, code, **kwargs):
        return add_barcode(
            actor=self.owner, store=self.store, product=self.product, code=code, **kwargs
        )

    def link(self, variant, barcode, **kwargs):
        return link_barcode(
            actor=self.owner, store=self.store, variant=variant, barcode=barcode, **kwargs
        )

    def approve(self, product=None):
        product = product or self.product
        CatalogProduct.objects.filter(pk=product.pk).update(
            status=CatalogProduct.Status.APPROVED, is_active=True
        )

    def hidden_product_with(self, code):
        """کالای پیش‌نویس فروشگاه دیگر که برای این فروشنده دیدنی نیست."""
        other_owner, other_store = make_store()
        hidden = create_product(actor=other_owner, store=other_store, name="مخفی")
        add_barcode(actor=other_owner, store=other_store, product=hidden, code=code)
        return hidden


class AddBarcodeTests(BarcodeTestBase):
    def test_single_variant_auto_linked_as_primary(self):
        barcode = self.add(CODE_A)
        self.assertEqual(barcode.product_id, self.product.pk)
        link = self.default.variant_barcodes.get()
        self.assertEqual(link.barcode_id, barcode.pk)
        self.assertTrue(link.is_primary)

    def test_multi_variant_without_variant_not_linked(self):
        self.new_variant()
        barcode = self.add(CODE_A)
        self.assertFalse(barcode.variant_links.exists())

    def test_with_explicit_variant(self):
        variant = self.new_variant()
        barcode = self.add(CODE_A, variant=variant)
        self.assertTrue(
            variant.variant_barcodes.filter(barcode=barcode, is_primary=True).exists()
        )
        self.assertFalse(self.default.variant_barcodes.exists())

    def test_variant_of_other_product_rejected(self):
        other = self.new_product("دیگر")
        with self.assertRaises(CatalogValidationError):
            self.add(CODE_A, variant=other.variants.get())

    def test_duplicate_on_same_product_rejected(self):
        self.add(CODE_A)
        with self.assertRaises(CatalogValidationError):
            self.add(CODE_A)
        self.assertEqual(Barcode.objects.count(), 1)

    def test_visible_owner_reports_product(self):
        public = create_product(actor=self.admin, store=None, name="عمومی")
        self.approve(public)
        add_barcode(actor=self.admin, store=None, product=public, code=CODE_A)
        with self.assertRaises(BarcodeBelongsToOtherProductError) as cm:
            self.add(CODE_A)
        self.assertIn(str(public.pk), str(cm.exception.detail))

    def test_hidden_owner_gets_generic_error(self):
        self.hidden_product_with(CODE_A)
        with self.assertRaises(BarcodeAlreadyUsedError) as cm:
            self.add(CODE_A)
        self.assertNotIn("مخفی", str(cm.exception.detail))

    def test_admin_sees_hidden_owner(self):
        self.hidden_product_with(CODE_A)
        with self.assertRaises(BarcodeBelongsToOtherProductError):
            add_barcode(
                actor=self.admin, store=None, product=self.product, code=CODE_A
            )

    def test_seller_cannot_add_to_approved_product(self):
        self.approve()
        with self.assertRaises(ProductNotEditableError):
            self.add(CODE_A)


class LinkBarcodeTests(BarcodeTestBase):
    def test_link_to_second_variant(self):
        barcode = self.add(CODE_A)
        variant = self.new_variant()
        link = self.link(variant, barcode)
        self.assertTrue(link.is_primary)
        self.assertEqual(barcode.variant_links.count(), 2)

    def test_primary_moves_when_requested(self):
        variant = self.new_variant()
        first = self.add(CODE_A, variant=variant)
        second = self.add(CODE_B)
        self.link(variant, second, is_primary=True)
        primary = variant.variant_barcodes.get(is_primary=True)
        self.assertEqual(primary.barcode_id, second.pk)
        self.assertFalse(variant.variant_barcodes.get(barcode=first).is_primary)

    def test_variant_of_other_product_rejected(self):
        barcode = self.add(CODE_A)
        other = self.new_product("دیگر")
        with self.assertRaises(CatalogValidationError):
            self.link(other.variants.get(), barcode)

    def test_duplicate_link_rejected(self):
        barcode = self.add(CODE_A)
        with self.assertRaises(CatalogValidationError):
            self.link(self.default, barcode)


class RemoveBarcodeTests(BarcodeTestBase):
    def two_barcodes_on_default(self):
        first = self.add(CODE_A)
        self.new_variant()
        second = self.add(CODE_B)
        self.link(self.default, second)
        return first, second

    def test_unlink_primary_promotes_other(self):
        first, second = self.two_barcodes_on_default()
        unlink_barcode(
            actor=self.owner, store=self.store, variant=self.default, barcode=first
        )
        link = self.default.variant_barcodes.get()
        self.assertEqual(link.barcode_id, second.pk)
        self.assertTrue(link.is_primary)
        self.assertTrue(Barcode.objects.filter(pk=first.pk).exists())

    def test_remove_deletes_barcode_and_links(self):
        barcode = self.add(CODE_A)
        remove_barcode(actor=self.owner, store=self.store, barcode=barcode)
        self.assertFalse(Barcode.objects.filter(pk=barcode.pk).exists())
        self.assertFalse(VariantBarcode.objects.exists())

    def test_remove_primary_promotes_other(self):
        first, second = self.two_barcodes_on_default()
        remove_barcode(actor=self.owner, store=self.store, barcode=first)
        link = self.default.variant_barcodes.get()
        self.assertEqual(link.barcode_id, second.pk)
        self.assertTrue(link.is_primary)

    def test_seller_cannot_remove_from_approved_product(self):
        barcode = self.add(CODE_A)
        self.approve()
        with self.assertRaises(ProductNotEditableError):
            remove_barcode(actor=self.owner, store=self.store, barcode=barcode)
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())


class BarcodeAuditTests(BarcodeTestBase):
    def test_add_is_logged(self):
        self.add(" 6260 0000 00011 ")
        log = AuditLog.objects.get(action="catalog.barcode_added")
        self.assertEqual(log.metadata["code"], CODE_A)
        self.assertEqual(log.metadata["variant_id"], self.default.pk)

    def test_remove_is_logged(self):
        barcode = self.add(CODE_A)
        remove_barcode(actor=self.owner, store=self.store, barcode=barcode)
        log = AuditLog.objects.get(action="catalog.barcode_removed")
        self.assertEqual(log.metadata["code"], CODE_A)


class AddBarcodePrimaryTests(BarcodeTestBase):
    def test_new_primary_replaces_old_primary(self):
        first = self.add(CODE_A)
        second = self.add(CODE_B, variant=self.default, is_primary=True)
        first_link = VariantBarcode.objects.get(variant=self.default, barcode=first)
        second_link = VariantBarcode.objects.get(variant=self.default, barcode=second)
        self.assertFalse(first_link.is_primary)
        self.assertTrue(second_link.is_primary)

    def test_second_barcode_is_not_primary_by_default(self):
        first = self.add(CODE_A)
        second = self.add(CODE_B, variant=self.default)
        first_link = VariantBarcode.objects.get(variant=self.default, barcode=first)
        second_link = VariantBarcode.objects.get(variant=self.default, barcode=second)
        self.assertTrue(first_link.is_primary)
        self.assertFalse(second_link.is_primary)