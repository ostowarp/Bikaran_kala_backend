from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import (
    client_for,
    items,
    make_attribute,
    make_barcode,
    make_brand,
    make_category,
    make_option,
    make_product,
    make_variant,
)
from apps.catalog.models import (
    CatalogProduct,
    ProductSpecValue,
    VariantOptionValue,
)

Status = CatalogProduct.Status

CODE = "12345678"

LIST_FIELDS = {
    "id", "name", "english_name", "brand", "brand_name",
    "category", "category_name",
    "unit", "unit_name", "description", "is_active", "status",
    "created_at", "updated_at", "is_mine", "can_edit",
}
DETAIL_FIELDS = LIST_FIELDS | {"variants", "spec_values", "barcodes", "images"}


def _list_url(store):
    return reverse("store-catalog-product-list", args=[store.pk])


def _barcode_url(store):
    return reverse("store-catalog-product-by-barcode", args=[store.pk])


def _detail_url(store, product_id):
    return reverse("store-catalog-product-detail", args=[store.pk, product_id])


def _ids(response):
    return [item["id"] for item in items(response)]


def _other_store_product(**kwargs):
    """کالایی که فروشگاه دیگری ساخته است."""
    other_owner, other_store = make_store()
    return make_product(store=other_store, created_by=other_owner, **kwargs)


class SellerProductAccessTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.product = make_product(
            name="Mine",
            store=self.store,
            created_by=self.owner,
            status=Status.DRAFT,
        )
        make_barcode(self.product, code=CODE)

    def _get_all(self, api):
        return [
            api.get(_list_url(self.store)),
            api.get(_barcode_url(self.store), {"code": CODE}),
            api.get(_detail_url(self.store, self.product.pk)),
        ]

    def test_anonymous_is_rejected(self):
        for response in self._get_all(APIClient()):
            self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404(self):
        for response in self._get_all(client_for(make_user())):
            self.assertEqual(response.status_code, 404)

    def test_unknown_store_returns_404(self):
        url = reverse("store-catalog-product-list", args=[999999])
        self.assertEqual(client_for(self.owner).get(url).status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        for response in self._get_all(client_for(member)):
            self.assertEqual(response.status_code, 403)

    def test_view_only_member_can_use_all_endpoints(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        for response in self._get_all(client_for(viewer)):
            self.assertEqual(response.status_code, 200)


class SellerProductListTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.url = _list_url(self.store)

    def _mine(self, **kwargs):
        return make_product(store=self.store, created_by=self.owner, **kwargs)

    def test_sees_own_products_in_every_status(self):
        made = [
            self._mine(name="D", status=Status.DRAFT),
            self._mine(name="P", status=Status.PENDING),
            self._mine(name="A", status=Status.APPROVED),
            self._mine(name="R", status=Status.REJECTED),
        ]
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(_ids(response), [p.id for p in made])

    def test_sees_approved_active_product_of_other_store(self):
        other = _other_store_product(
            name="Public", status=Status.APPROVED, is_active=True
        )
        response = self.api.get(self.url)
        self.assertEqual(_ids(response), [other.id])

    def test_hides_unapproved_products_of_other_store(self):
        for status in (Status.DRAFT, Status.PENDING, Status.REJECTED):
            _other_store_product(name=f"X {status}", status=status)
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_ids(response), [])

    def test_hides_inactive_approved_product_of_other_store(self):
        _other_store_product(
            name="Hidden", status=Status.APPROVED, is_active=False
        )
        self.assertEqual(_ids(self.api.get(self.url)), [])

    def test_admin_draft_is_hidden_but_admin_approved_is_visible(self):
        make_product(name="Admin draft", status=Status.DRAFT)
        approved = make_product(
            name="Admin approved", status=Status.APPROVED, is_active=True
        )
        self.assertEqual(_ids(self.api.get(self.url)), [approved.id])

    def test_sees_own_inactive_approved_product(self):
        mine = self._mine(
            name="Mine", status=Status.APPROVED, is_active=False
        )
        self.assertEqual(_ids(self.api.get(self.url)), [mine.id])

    def test_filter_by_brand(self):
        brand_one = make_brand()
        brand_two = make_brand()
        wanted = self._mine(name="One", status=Status.DRAFT, brand=brand_one)
        self._mine(name="Two", status=Status.DRAFT, brand=brand_two)
        response = self.api.get(self.url, {"brand_id": brand_one.id})
        self.assertEqual(_ids(response), [wanted.id])

    def test_filter_by_category(self):
        category_one = make_category()
        category_two = make_category()
        wanted = self._mine(
            name="One", status=Status.DRAFT, category=category_one
        )
        self._mine(name="Two", status=Status.DRAFT, category=category_two)
        response = self.api.get(self.url, {"category_id": category_one.id})
        self.assertEqual(_ids(response), [wanted.id])

    def test_search_by_name(self):
        wanted = self._mine(name="Alpha Phone", status=Status.DRAFT)
        self._mine(name="Beta Tablet", status=Status.DRAFT)
        response = self.api.get(self.url, {"search": "phone"})
        self.assertEqual(_ids(response), [wanted.id])

    def test_search_ignores_arabic_persian_letter_difference(self):
        wanted = self._mine(
            name="\u06a9\u06cc\u0641 \u0686\u0631\u0645", status=Status.DRAFT
        )
        self._mine(name="Other", status=Status.DRAFT)
        response = self.api.get(self.url, {"search": "\u0643\u064a\u0641"})
        self.assertEqual(_ids(response), [wanted.id])

    def test_search_by_exact_barcode_digits(self):
        wanted = self._mine(name="Alpha", status=Status.DRAFT)
        make_barcode(wanted, code=CODE)
        self._mine(name="Beta", status=Status.DRAFT)
        response = self.api.get(self.url, {"search": CODE})
        self.assertEqual(_ids(response), [wanted.id])

    def test_search_by_barcode_does_not_reveal_invisible_product(self):
        hidden = _other_store_product(name="Secret", status=Status.DRAFT)
        make_barcode(hidden, code=CODE)
        response = self.api.get(self.url, {"search": CODE})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_ids(response), [])

    def test_invalid_brand_id_returns_400(self):
        response = self.api.get(self.url, {"brand_id": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_invalid_category_id_returns_400(self):
        response = self.api.get(self.url, {"category_id": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_list_item_has_exact_fields(self):
        self._mine(name="Alpha", status=Status.DRAFT)
        item = items(self.api.get(self.url))[0]
        self.assertEqual(set(item), LIST_FIELDS)

    def test_is_mine_and_can_edit_for_own_products(self):
        expected = {
            Status.DRAFT: True,
            Status.PENDING: False,
            Status.APPROVED: False,
            Status.REJECTED: True,
        }
        made = {
            status: self._mine(name=f"N {status}", status=status)
            for status in expected
        }
        rows = {row["id"]: row for row in items(self.api.get(self.url))}
        for status, product in made.items():
            row = rows[product.id]
            self.assertIs(row["is_mine"], True)
            self.assertIs(row["can_edit"], expected[status])

    def test_other_store_product_is_not_mine_and_not_editable(self):
        other = _other_store_product(
            name="Public", status=Status.APPROVED, is_active=True
        )
        row = items(self.api.get(self.url))[0]
        self.assertEqual(row["id"], other.id)
        self.assertIs(row["is_mine"], False)
        self.assertIs(row["can_edit"], False)


class SellerProductByBarcodeTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.url = _barcode_url(self.store)

    def _mine(self, **kwargs):
        return make_product(store=self.store, created_by=self.owner, **kwargs)

    def test_finds_own_product(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        make_barcode(product, code=CODE)
        response = self.api.get(self.url, {"code": CODE})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)
        self.assertIs(response.data["is_mine"], True)
        self.assertEqual(response.data["barcodes"][0]["code"], CODE)

    def test_finds_approved_active_product_of_other_store(self):
        other = _other_store_product(
            name="Public", status=Status.APPROVED, is_active=True
        )
        make_barcode(other, code=CODE)
        response = self.api.get(self.url, {"code": CODE})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], other.id)
        self.assertIs(response.data["is_mine"], False)

    def test_invisible_product_looks_like_missing(self):
        hidden = _other_store_product(name="Secret", status=Status.DRAFT)
        make_barcode(hidden, code=CODE)
        response = self.api.get(self.url, {"code": CODE})
        unknown = self.api.get(self.url, {"code": "87654321"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(response.data, unknown.data)

    def test_unknown_code_returns_404(self):
        response = self.api.get(self.url, {"code": CODE})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_missing_code_returns_400(self):
        self.assertEqual(self.api.get(self.url).status_code, 400)

    def test_blank_code_returns_400(self):
        response = self.api.get(self.url, {"code": "   "})
        self.assertEqual(response.status_code, 400)

    def test_non_digit_code_returns_400(self):
        response = self.api.get(self.url, {"code": "abc12345"})
        self.assertEqual(response.status_code, 400)

    def test_too_short_code_returns_400(self):
        response = self.api.get(self.url, {"code": "1234"})
        self.assertEqual(response.status_code, 400)

    def test_persian_digits_are_normalized(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        make_barcode(product, code=CODE)
        persian = "\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8"
        response = self.api.get(self.url, {"code": persian})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)

    def test_spaces_are_removed(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        make_barcode(product, code=CODE)
        response = self.api.get(self.url, {"code": "1234 5678"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)


class SellerProductDetailTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)

    def _mine(self, **kwargs):
        return make_product(store=self.store, created_by=self.owner, **kwargs)

    def _get(self, product_id):
        return self.api.get(_detail_url(self.store, product_id))

    def test_own_product_detail(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        response = self._get(product.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)
        self.assertIs(response.data["is_mine"], True)
        self.assertIs(response.data["can_edit"], True)

    def test_other_store_approved_product_detail(self):
        other = _other_store_product(
            name="Public", status=Status.APPROVED, is_active=True
        )
        response = self._get(other.id)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data["is_mine"], False)
        self.assertIs(response.data["can_edit"], False)

    def test_other_store_draft_returns_404(self):
        other = _other_store_product(name="Secret", status=Status.DRAFT)
        response = self._get(other.id)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_other_store_inactive_approved_returns_404(self):
        other = _other_store_product(
            name="Off", status=Status.APPROVED, is_active=False
        )
        self.assertEqual(self._get(other.id).status_code, 404)

    def test_admin_draft_returns_404(self):
        product = make_product(name="Admin draft", status=Status.DRAFT)
        self.assertEqual(self._get(product.id).status_code, 404)

    def test_missing_product_returns_404(self):
        self.assertEqual(self._get(999999).status_code, 404)

    def test_detail_has_exact_fields(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        response = self._get(product.id)
        self.assertEqual(set(response.data), DETAIL_FIELDS)

    def test_detail_includes_variants_barcodes_and_specs(self):
        product = self._mine(name="Mine", status=Status.DRAFT)
        variant = make_variant(product, name="Red")
        barcode = make_barcode(product, code=CODE)
        attribute = make_attribute()
        option = make_option(attribute)
        VariantOptionValue.objects.create(
            variant=variant, attribute=attribute, option=option
        )
        number_attribute = make_attribute(value_type="number")
        ProductSpecValue.objects.create(
            product=product,
            attribute=number_attribute,
            value_number=Decimal("6.7"),
        )
        response = self._get(product.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["variants"]), 1)
        values = response.data["variants"][0]["option_values"]
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0]["option"], option.id)
        self.assertEqual(len(response.data["barcodes"]), 1)
        self.assertEqual(response.data["barcodes"][0]["code"], barcode.code)
        specs = response.data["spec_values"]
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["attribute"], number_attribute.id)
        self.assertEqual(Decimal(str(specs[0]["value_number"])), Decimal("6.7"))