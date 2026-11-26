from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import (
    client_for,
    make_barcode,
    make_category,
    make_product,
    make_variant,
)
from apps.catalog.models import Barcode, CatalogProduct, VariantBarcode

Status = CatalogProduct.Status
MISSING_ID = 999999
CODE_A = "6260000000011"
CODE_B = "6260000000028"
NEW_1 = "6260000000035"
NEW_2 = "6260000000042"


def _persian(text):
    """رقم‌های لاتین را به رقم‌های فارسی تبدیل می‌کند."""
    return "".join(chr(0x06F0 + int(digit)) for digit in text)


def _create_url(store, product_id):
    return reverse("store-catalog-product-barcode-create", args=[store.pk, product_id])


def _barcode_url(store, barcode_id):
    return reverse("store-catalog-barcode-detail", args=[store.pk, barcode_id])


def _variant_create_url(store, variant_id):
    return reverse("store-catalog-variant-barcode-create", args=[store.pk, variant_id])


def _variant_detail_url(store, variant_id, barcode_id):
    return reverse(
        "store-catalog-variant-barcode-detail",
        args=[store.pk, variant_id, barcode_id],
    )


class SellerBarcodeTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = make_category()
        self.product = self.mine(Status.DRAFT)
        self.default = self.product.variants.get(is_default=True)
        self.extra = make_variant(self.product, name="Extra")
        self.barcode = make_barcode(self.product, code=CODE_A)
        self.api = client_for(self.owner)

    def mine(self, status):
        product = make_product(
            store=self.store,
            created_by=self.owner,
            category=self.category,
            status=status,
        )
        make_variant(product, name="Base", is_default=True)
        return product

    def other(self, status, **kwargs):
        other_owner, other_store = make_store()
        product = make_product(
            store=other_store,
            created_by=other_owner,
            category=self.category,
            status=status,
            **kwargs,
        )
        make_variant(product, name="Base", is_default=True)
        return product

    def link(self, variant, barcode, primary=False):
        return VariantBarcode.objects.create(
            variant=variant, barcode=barcode, is_primary=primary
        )

    def calls(self):
        """هر چهار endpoint روی کالای پیش‌نویس خود فروشگاه."""
        return [
            ("post", _create_url(self.store, self.product.pk), {"code": NEW_1}),
            ("delete", _barcode_url(self.store, self.barcode.pk), None),
            (
                "post",
                _variant_create_url(self.store, self.extra.pk),
                {"code": NEW_2},
            ),
            (
                "delete",
                _variant_detail_url(self.store, self.extra.pk, self.barcode.pk),
                None,
            ),
        ]

    def send(self, api, call):
        method, url, body = call
        return getattr(api, method)(url, body, format="json")

    def code(self, response):
        return response.data["error"]["code"]


class SellerBarcodeAccessTests(SellerBarcodeTestBase):
    def test_anonymous_is_rejected(self):
        for call in self.calls():
            with self.subTest(url=call[1]):
                response = self.send(APIClient(), call)
                self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404(self):
        api = client_for(make_user())
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        api = client_for(member)
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 403)

    def test_view_only_member_gets_403(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        api = client_for(viewer)
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 403)


class SellerProductBarcodeCreateTests(SellerBarcodeTestBase):
    def url(self, product=None):
        return _create_url(self.store, (product or self.product).pk)

    def post(self, code, product=None):
        return self.api.post(self.url(product), {"code": code}, format="json")

    def test_create_returns_201_detail_and_hides_creator(self):
        response = self.post(NEW_1)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["id"], self.product.pk)
        self.assertEqual(len(response.data["barcodes"]), 2)
        self.assertTrue(
            Barcode.objects.filter(code=NEW_1, product=self.product).exists()
        )
        self.assertNotIn("created_by", response.data)
        self.assertNotIn("created_by_store_id", response.data)

    def test_create_converts_persian_digits(self):
        response = self.post(_persian(NEW_1))
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Barcode.objects.filter(code=NEW_1).exists())

    def test_single_variant_product_attaches_barcode(self):
        product = self.mine(Status.DRAFT)
        variant = product.variants.get()
        response = self.post(NEW_1, product)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            VariantBarcode.objects.filter(
                variant=variant, barcode__code=NEW_1
            ).exists()
        )

    def test_multi_variant_product_does_not_attach(self):
        response = self.post(NEW_1)
        self.assertEqual(response.status_code, 201)
        self.assertFalse(
            VariantBarcode.objects.filter(barcode__code=NEW_1).exists()
        )

    def test_non_string_code_returns_400(self):
        response = self.post(int(NEW_1))
        self.assertEqual(response.status_code, 400)

    def test_too_short_code_returns_400(self):
        response = self.post("123")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")

    def test_unknown_field_returns_400(self):
        body = {"code": NEW_1, "price": 5}
        response = self.api.post(self.url(), body, format="json")
        self.assertEqual(response.status_code, 400)

    def test_duplicate_on_same_product_returns_400(self):
        response = self.post(CODE_A)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")

    def test_code_of_visible_other_product_is_rejected(self):
        approved = self.other(Status.APPROVED)
        make_barcode(approved, code=NEW_1)
        response = self.post(NEW_1)
        self.assertEqual(self.code(response), "barcode_belongs_to_other_product")
        self.assertFalse(Barcode.objects.filter(product=self.product, code=NEW_1))

    def test_code_of_invisible_product_hides_details(self):
        secret = self.other(Status.DRAFT, name="SecretName")
        make_barcode(secret, code=NEW_1)
        response = self.post(NEW_1)
        self.assertEqual(self.code(response), "barcode_already_used")
        self.assertNotIn("SecretName", response.content.decode())

    def test_own_approved_returns_403(self):
        product = self.mine(Status.APPROVED)
        response = self.post(NEW_1, product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_other_store_approved_returns_403(self):
        product = self.other(Status.APPROVED)
        response = self.post(NEW_1, product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_other_store_draft_returns_404(self):
        product = self.other(Status.DRAFT)
        response = self.post(NEW_1, product)
        self.assertEqual(response.status_code, 404)

    def test_rejected_product_works(self):
        product = self.mine(Status.REJECTED)
        response = self.post(NEW_1, product)
        self.assertEqual(response.status_code, 201)


class SellerBarcodeDeleteTests(SellerBarcodeTestBase):
    def test_delete_returns_204(self):
        url = _barcode_url(self.store, self.barcode.pk)
        response = self.api.delete(url)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Barcode.objects.filter(pk=self.barcode.pk).exists())

    def test_delete_removes_variant_links(self):
        self.link(self.extra, self.barcode, primary=True)
        url = _barcode_url(self.store, self.barcode.pk)
        response = self.api.delete(url)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(VariantBarcode.objects.filter(variant=self.extra).exists())

    def test_unknown_barcode_returns_404(self):
        response = self.api.delete(_barcode_url(self.store, MISSING_ID))
        self.assertEqual(response.status_code, 404)

    def test_own_approved_returns_403(self):
        product = self.mine(Status.APPROVED)
        barcode = make_barcode(product, code=NEW_1)
        response = self.api.delete(_barcode_url(self.store, barcode.pk))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())

    def test_other_store_approved_returns_403(self):
        product = self.other(Status.APPROVED)
        barcode = make_barcode(product, code=NEW_1)
        response = self.api.delete(_barcode_url(self.store, barcode.pk))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())

    def test_other_store_draft_returns_404(self):
        product = self.other(Status.DRAFT)
        barcode = make_barcode(product, code=NEW_1)
        response = self.api.delete(_barcode_url(self.store, barcode.pk))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())


class SellerVariantBarcodeCreateTests(SellerBarcodeTestBase):
    def url(self, variant=None):
        return _variant_create_url(self.store, (variant or self.extra).pk)

    def post(self, body, variant=None):
        return self.api.post(self.url(variant), body, format="json")

    def test_add_by_code_attaches_as_primary(self):
        response = self.post({"code": NEW_1})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["id"], self.product.pk)
        link = VariantBarcode.objects.get(variant=self.extra, barcode__code=NEW_1)
        self.assertTrue(link.is_primary)

    def test_new_primary_replaces_old(self):
        old = self.link(self.extra, self.barcode, primary=True)
        response = self.post({"code": NEW_1, "is_primary": True})
        self.assertEqual(response.status_code, 201)
        old.refresh_from_db()
        self.assertFalse(old.is_primary)
        new = VariantBarcode.objects.get(variant=self.extra, barcode__code=NEW_1)
        self.assertTrue(new.is_primary)

    def test_link_existing_barcode(self):
        response = self.post({"barcode_id": self.barcode.pk})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["id"], self.product.pk)
        self.assertTrue(
            VariantBarcode.objects.filter(
                variant=self.extra, barcode=self.barcode
            ).exists()
        )

    def test_link_already_linked_returns_400(self):
        self.link(self.extra, self.barcode)
        response = self.post({"barcode_id": self.barcode.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")

    def test_both_code_and_barcode_id_returns_400(self):
        response = self.post({"code": NEW_1, "barcode_id": self.barcode.pk})
        self.assertEqual(response.status_code, 400)

    def test_neither_code_nor_barcode_id_returns_400(self):
        response = self.post({"is_primary": True})
        self.assertEqual(response.status_code, 400)

    def test_barcode_of_other_product_returns_400(self):
        second = self.mine(Status.DRAFT)
        foreign = make_barcode(second, code=CODE_B)
        response = self.post({"barcode_id": foreign.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")
        self.assertFalse(VariantBarcode.objects.filter(barcode=foreign).exists())

    def test_unknown_barcode_id_returns_400(self):
        response = self.post({"barcode_id": MISSING_ID})
        self.assertEqual(response.status_code, 400)

    def test_unknown_variant_returns_404(self):
        url = _variant_create_url(self.store, MISSING_ID)
        response = self.api.post(url, {"code": NEW_1}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_own_approved_returns_403(self):
        variant = self.mine(Status.APPROVED).variants.get()
        response = self.post({"code": NEW_1}, variant)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_other_store_approved_returns_403(self):
        variant = self.other(Status.APPROVED).variants.get()
        response = self.post({"code": NEW_1}, variant)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_other_store_draft_returns_404(self):
        variant = self.other(Status.DRAFT).variants.get()
        response = self.post({"code": NEW_1}, variant)
        self.assertEqual(response.status_code, 404)


class SellerVariantBarcodeDeleteTests(SellerBarcodeTestBase):
    def url(self, variant, barcode):
        return _variant_detail_url(self.store, variant.pk, barcode.pk)

    def test_unlink_returns_204_and_keeps_barcode(self):
        self.link(self.extra, self.barcode, primary=True)
        response = self.api.delete(self.url(self.extra, self.barcode))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(VariantBarcode.objects.filter(variant=self.extra).exists())
        self.assertTrue(Barcode.objects.filter(pk=self.barcode.pk).exists())

    def test_unlink_primary_promotes_next(self):
        second = make_barcode(self.product, code=CODE_B)
        self.link(self.extra, self.barcode, primary=True)
        remaining = self.link(self.extra, second, primary=False)
        response = self.api.delete(self.url(self.extra, self.barcode))
        self.assertEqual(response.status_code, 204)
        remaining.refresh_from_db()
        self.assertTrue(remaining.is_primary)

    def test_not_linked_returns_400(self):
        response = self.api.delete(self.url(self.extra, self.barcode))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")

    def test_unknown_barcode_returns_404(self):
        url = _variant_detail_url(self.store, self.extra.pk, MISSING_ID)
        self.assertEqual(self.api.delete(url).status_code, 404)

    def test_unknown_variant_returns_404(self):
        url = _variant_detail_url(self.store, MISSING_ID, self.barcode.pk)
        self.assertEqual(self.api.delete(url).status_code, 404)

    def test_own_approved_returns_403(self):
        product = self.mine(Status.APPROVED)
        variant = product.variants.get()
        barcode = make_barcode(product, code=NEW_1)
        self.link(variant, barcode, primary=True)
        response = self.api.delete(self.url(variant, barcode))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")
        self.assertTrue(VariantBarcode.objects.filter(variant=variant).exists())

    def test_other_store_approved_returns_403(self):
        product = self.other(Status.APPROVED)
        variant = product.variants.get()
        barcode = make_barcode(product, code=NEW_1)
        self.link(variant, barcode, primary=True)
        response = self.api.delete(self.url(variant, barcode))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")
        self.assertTrue(VariantBarcode.objects.filter(variant=variant).exists())

    def test_other_store_draft_returns_404(self):
        product = self.other(Status.DRAFT)
        variant = product.variants.get()
        barcode = make_barcode(product, code=NEW_1)
        self.link(variant, barcode, primary=True)
        response = self.api.delete(self.url(variant, barcode))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(VariantBarcode.objects.filter(variant=variant).exists())

    def test_barcode_of_invisible_product_returns_404(self):
        secret = self.other(Status.DRAFT)
        foreign = make_barcode(secret, code=NEW_1)
        response = self.api.delete(self.url(self.extra, foreign))
        self.assertEqual(response.status_code, 404)