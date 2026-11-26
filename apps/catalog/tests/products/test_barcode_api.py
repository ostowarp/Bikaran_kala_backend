from django.test import TestCase

from apps.access.factories import make_user
from apps.catalog.factories import client_for, make_staff
from apps.catalog.models import Barcode, VariantBarcode
from apps.catalog.products import barcode_services
from apps.catalog.products import services as product_services
from apps.catalog.products import variant_services

PRODUCTS = "/api/v1/admin/catalog/products/"
VARIANTS = "/api/v1/admin/catalog/variants/"
BARCODES = "/api/v1/admin/catalog/barcodes/"
VIEW = "platform.catalog.product.view"
UPDATE = "platform.catalog.product.update"

CODE_A = "6260000000011"
CODE_B = "6260000000028"


def _product_url(product_id):
    return f"{PRODUCTS}{product_id}/barcodes/"


def _barcode_url(barcode_id):
    return f"{BARCODES}{barcode_id}/"


def _variant_url(variant_id):
    return f"{VARIANTS}{variant_id}/barcodes/"


def _variant_barcode_url(variant_id, barcode_id):
    return f"{VARIANTS}{variant_id}/barcodes/{barcode_id}/"


def _draft(name="Alpha"):
    return product_services.create_product(
        actor=make_user(), store=None, name=name
    )


def _other_product_with(code):
    product = _draft("OtherProduct")
    barcode_services.add_barcode(
        actor=make_user(), store=None, product=product, code=code
    )
    return product


def _row(response, variant_id):
    """ردیف یک واریانت را از پاسخ جزئیات کالا برمی‌دارد."""
    return next(v for v in response.data["variants"] if v["id"] == variant_id)


def _codes(row):
    return [item["code"] for item in row["barcodes"]]


class ProductBarcodeApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.product = _draft()
        self.default = self.product.variants.get(is_default=True)

    def post(self, data, product_id=None, api=None):
        api = api or self.api
        return api.post(
            _product_url(product_id or self.product.pk), data, format="json"
        )

    def test_requires_update_permission(self):
        view_only = client_for(make_staff([VIEW]))
        response = self.post({"code": CODE_A}, api=view_only)
        self.assertEqual(response.status_code, 403)

    def test_adds_barcode(self):
        response = self.post({"code": CODE_A})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            [item["code"] for item in response.data["barcodes"]], [CODE_A]
        )
        self.assertEqual(Barcode.objects.filter(product=self.product).count(), 1)

    def test_single_variant_is_auto_linked_as_primary(self):
        response = self.post({"code": CODE_A})
        row = _row(response, self.default.pk)
        self.assertEqual(_codes(row), [CODE_A])
        self.assertIs(row["barcodes"][0]["is_primary"], True)

    def test_persian_digits_are_normalized(self):
        persian = "".join(chr(0x06F0 + int(digit)) for digit in CODE_A)
        response = self.post({"code": persian})
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Barcode.objects.filter(code=CODE_A).exists())

    def test_invalid_code_rejected(self):
        response = self.post({"code": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_number_instead_of_string_rejected(self):
        response = self.post({"code": 6260000000011})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Barcode.objects.exists())

    def test_duplicate_on_same_product_rejected(self):
        self.post({"code": CODE_A})
        response = self.post({"code": CODE_A})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_barcode_of_other_product_reported(self):
        _other_product_with(CODE_A)
        response = self.post({"code": CODE_A})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "barcode_belongs_to_other_product"
        )
        self.assertIn("OtherProduct", str(response.data))

    def test_unknown_product_returns_404(self):
        response = self.post({"code": CODE_A}, product_id=999999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_unknown_field_rejected(self):
        response = self.post({"code": CODE_A, "other": 1})
        self.assertEqual(response.status_code, 400)

    def test_get_is_not_allowed(self):
        response = self.api.get(_product_url(self.product.pk))
        self.assertEqual(response.status_code, 405)


class BarcodeDeleteApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.actor = make_user()
        self.product = _draft()
        self.default = self.product.variants.get(is_default=True)

    def add(self, code, **kwargs):
        return barcode_services.add_barcode(
            actor=self.actor,
            store=None,
            product=self.product,
            code=code,
            **kwargs,
        )

    def test_requires_update_permission(self):
        barcode = self.add(CODE_A)
        view_only = client_for(make_staff([VIEW]))
        response = view_only.delete(_barcode_url(barcode.pk))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())

    def test_removes_barcode_and_returns_204(self):
        barcode = self.add(CODE_A)
        response = self.api.delete(_barcode_url(barcode.pk))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertFalse(Barcode.objects.filter(pk=barcode.pk).exists())
        self.assertFalse(VariantBarcode.objects.filter(variant=self.default).exists())

    def test_removing_primary_promotes_other(self):
        first = self.add(CODE_A)
        second = self.add(CODE_B, variant=self.default)
        response = self.api.delete(_barcode_url(first.pk))
        self.assertEqual(response.status_code, 204)
        link = VariantBarcode.objects.get(variant=self.default, barcode=second)
        self.assertTrue(link.is_primary)

    def test_unknown_barcode_returns_404(self):
        response = self.api.delete(_barcode_url(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )


class VariantBarcodeCreateApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.actor = make_user()
        self.product = _draft()
        self.default = self.product.variants.get(is_default=True)
        self.second = variant_services.create_variant(
            actor=self.actor, store=None, product=self.product, name="Red"
        )

    def add(self, code, **kwargs):
        return barcode_services.add_barcode(
            actor=self.actor,
            store=None,
            product=self.product,
            code=code,
            **kwargs,
        )

    def post(self, data, variant_id=None, api=None):
        api = api or self.api
        return api.post(
            _variant_url(variant_id or self.second.pk), data, format="json"
        )

    def test_requires_update_permission(self):
        view_only = client_for(make_staff([VIEW]))
        response = self.post({"code": CODE_A}, api=view_only)
        self.assertEqual(response.status_code, 403)

    def test_adds_new_code_to_variant(self):
        response = self.post({"code": CODE_A})
        self.assertEqual(response.status_code, 201)
        second_row = _row(response, self.second.pk)
        self.assertEqual(_codes(second_row), [CODE_A])
        self.assertIs(second_row["barcodes"][0]["is_primary"], True)
        self.assertEqual(_codes(_row(response, self.default.pk)), [])
        self.assertEqual(
            [item["code"] for item in response.data["barcodes"]], [CODE_A]
        )

    def test_new_primary_code_replaces_old_primary(self):
        self.add(CODE_A, variant=self.second)
        response = self.post({"code": CODE_B, "is_primary": True})
        self.assertEqual(response.status_code, 201)
        row = _row(response, self.second.pk)
        self.assertEqual(_codes(row), [CODE_B, CODE_A])
        self.assertEqual(
            [item["is_primary"] for item in row["barcodes"]], [True, False]
        )

    def test_links_existing_barcode(self):
        barcode = self.add(CODE_A)
        response = self.post({"barcode_id": barcode.pk})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(_codes(_row(response, self.second.pk)), [CODE_A])
        self.assertEqual(_codes(_row(response, self.default.pk)), [])

    def test_link_with_primary(self):
        self.add(CODE_A, variant=self.second)
        barcode = self.add(CODE_B)
        response = self.post({"barcode_id": barcode.pk, "is_primary": True})
        self.assertEqual(response.status_code, 201)
        row = _row(response, self.second.pk)
        self.assertEqual(_codes(row), [CODE_B, CODE_A])
        self.assertEqual(
            [item["is_primary"] for item in row["barcodes"]], [True, False]
        )

    def test_barcode_of_other_product_rejected(self):
        _other_product_with(CODE_A)
        foreign = Barcode.objects.get(code=CODE_A)
        response = self.post({"barcode_id": foreign.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_linking_twice_rejected(self):
        barcode = self.add(CODE_A)
        self.post({"barcode_id": barcode.pk})
        response = self.post({"barcode_id": barcode.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_code_and_barcode_id_together_rejected(self):
        barcode = self.add(CODE_A)
        response = self.post({"code": CODE_B, "barcode_id": barcode.pk})
        self.assertEqual(response.status_code, 400)

    def test_neither_code_nor_barcode_id_rejected(self):
        response = self.post({"is_primary": True})
        self.assertEqual(response.status_code, 400)

    def test_unknown_barcode_id_rejected(self):
        response = self.post({"barcode_id": 999999})
        self.assertEqual(response.status_code, 400)

    def test_unknown_variant_returns_404(self):
        response = self.post({"code": CODE_A}, variant_id=999999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_new_code_of_other_product_reported(self):
        _other_product_with(CODE_A)
        response = self.post({"code": CODE_A})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "barcode_belongs_to_other_product"
        )


class VariantBarcodeDeleteApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.actor = make_user()
        self.product = _draft()
        self.second = variant_services.create_variant(
            actor=self.actor, store=None, product=self.product, name="Red"
        )

    def add(self, code, **kwargs):
        return barcode_services.add_barcode(
            actor=self.actor,
            store=None,
            product=self.product,
            code=code,
            **kwargs,
        )

    def test_requires_update_permission(self):
        barcode = self.add(CODE_A, variant=self.second)
        view_only = client_for(make_staff([VIEW]))
        response = view_only.delete(_variant_barcode_url(self.second.pk, barcode.pk))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            VariantBarcode.objects.filter(
                variant=self.second, barcode=barcode
            ).exists()
        )

    def test_unlink_keeps_barcode(self):
        barcode = self.add(CODE_A, variant=self.second)
        response = self.api.delete(_variant_barcode_url(self.second.pk, barcode.pk))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertFalse(
            VariantBarcode.objects.filter(
                variant=self.second, barcode=barcode
            ).exists()
        )
        self.assertTrue(Barcode.objects.filter(pk=barcode.pk).exists())

    def test_unlink_primary_promotes_other(self):
        first = self.add(CODE_A, variant=self.second)
        other = self.add(CODE_B, variant=self.second)
        response = self.api.delete(_variant_barcode_url(self.second.pk, first.pk))
        self.assertEqual(response.status_code, 204)
        link = VariantBarcode.objects.get(variant=self.second, barcode=other)
        self.assertTrue(link.is_primary)

    def test_unlink_when_not_linked_rejected(self):
        barcode = self.add(CODE_A)
        response = self.api.delete(_variant_barcode_url(self.second.pk, barcode.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_unknown_variant_returns_404(self):
        barcode = self.add(CODE_A)
        response = self.api.delete(_variant_barcode_url(999999, barcode.pk))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_unknown_barcode_returns_404(self):
        response = self.api.delete(_variant_barcode_url(self.second.pk, 999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )


class BarcodeOutputTests(TestCase):
    def test_detail_lists_barcodes_per_variant(self):
        api = client_for(make_staff([VIEW]))
        actor = make_user()
        product = _draft()
        default = product.variants.get(is_default=True)
        second = variant_services.create_variant(
            actor=actor, store=None, product=product, name="Red"
        )
        barcode_services.add_barcode(
            actor=actor, store=None, product=product, code=CODE_A, variant=second
        )
        response = api.get(f"{PRODUCTS}{product.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_codes(_row(response, second.pk)), [CODE_A])
        self.assertEqual(_codes(_row(response, default.pk)), [])
        item = _row(response, second.pk)["barcodes"][0]
        self.assertEqual(set(item), {"id", "code", "is_primary"})