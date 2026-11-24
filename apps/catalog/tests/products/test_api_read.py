from decimal import Decimal

from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.factories import (
    client_for,
    items,
    make_attribute,
    make_barcode,
    make_brand,
    make_category,
    make_option,
    make_product,
    make_staff,
    make_variant,
)
from apps.catalog.models import (
    CatalogProduct,
    ProductSpecValue,
    VariantOptionValue,
)

LIST = "/api/v1/admin/catalog/products/"
VIEW = "platform.catalog.product.view"
CREATE = "platform.catalog.product.create"


def _detail(product_id):
    return f"{LIST}{product_id}/"


def _ids(response):
    return [item["id"] for item in items(response)]


class ProductListApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([VIEW]))

    def test_requires_view_permission(self):
        plain = client_for(make_user())
        self.assertEqual(plain.get(LIST).status_code, 403)
        other = client_for(make_staff(["platform.catalog.brand_request.view"]))
        self.assertEqual(other.get(LIST).status_code, 403)
    
    def test_create_permission_implies_view(self):
        api = client_for(make_staff([CREATE]))
        self.assertEqual(api.get(LIST).status_code, 200)

    def test_lists_products(self):
        first = make_product(name="Alpha")
        second = make_product(name="Beta")
        response = self.api.get(LIST)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(_ids(response), [first.id, second.id])

    def test_list_items_have_no_detail_fields(self):
        make_product(name="Alpha")
        item = items(self.api.get(LIST))[0]
        self.assertNotIn("variants", item)
        self.assertNotIn("barcodes", item)
        self.assertNotIn("spec_values", item)

    def test_brandless_product_has_null_brand_name(self):
        make_product(name="Alpha")
        item = items(self.api.get(LIST))[0]
        self.assertIn("brand_name", item)
        self.assertIsNone(item["brand_name"])
        self.assertIsNone(item["category_name"])
        self.assertIsNone(item["unit_name"])

    def test_filter_by_status(self):
        draft = make_product(name="D", status=CatalogProduct.Status.DRAFT)
        approved = make_product(name="A", status=CatalogProduct.Status.APPROVED)
        make_product(name="P", status=CatalogProduct.Status.PENDING)
        response = self.api.get(LIST, {"status": "approved"})
        self.assertEqual(_ids(response), [approved.id])
        response = self.api.get(LIST, {"status": "draft"})
        self.assertEqual(_ids(response), [draft.id])

    def test_filter_by_brand(self):
        brand_one = make_brand()
        brand_two = make_brand()
        wanted = make_product(name="One", brand=brand_one)
        make_product(name="Two", brand=brand_two)
        response = self.api.get(LIST, {"brand_id": brand_one.id})
        self.assertEqual(_ids(response), [wanted.id])

    def test_filter_by_category(self):
        category_one = make_category()
        category_two = make_category()
        wanted = make_product(name="One", category=category_one)
        make_product(name="Two", category=category_two)
        response = self.api.get(LIST, {"category_id": category_one.id})
        self.assertEqual(_ids(response), [wanted.id])

    def test_filter_by_is_active(self):
        active = make_product(name="On", is_active=True)
        inactive = make_product(name="Off", is_active=False)
        response = self.api.get(LIST, {"is_active": "false"})
        self.assertEqual(_ids(response), [inactive.id])
        response = self.api.get(LIST, {"is_active": "true"})
        self.assertEqual(_ids(response), [active.id])

    def test_search_by_name(self):
        wanted = make_product(name="Alpha Phone")
        make_product(name="Beta Tablet")
        response = self.api.get(LIST, {"search": "phone"})
        self.assertEqual(_ids(response), [wanted.id])

    def test_search_ignores_arabic_persian_letter_difference(self):
        wanted = make_product(name="\u06a9\u06cc\u0641 \u0686\u0631\u0645")
        make_product(name="Other")
        response = self.api.get(LIST, {"search": "\u0643\u064a\u0641"})
        self.assertEqual(_ids(response), [wanted.id])

    def test_invalid_brand_id_returns_400(self):
        response = self.api.get(LIST, {"brand_id": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_invalid_is_active_returns_400(self):
        response = self.api.get(LIST, {"is_active": "maybe"})
        self.assertEqual(response.status_code, 400)

    def test_invalid_status_returns_400(self):
        response = self.api.get(LIST, {"status": "unknown"})
        self.assertEqual(response.status_code, 400)


class ProductDetailApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([VIEW]))

    def test_requires_view_permission(self):
        product = make_product(name="Alpha")
        plain = client_for(make_user())
        self.assertEqual(plain.get(_detail(product.id)).status_code, 403)

    def test_missing_product_returns_404(self):
        response = self.api.get(_detail(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_detail_includes_variants_and_barcodes(self):
        product = make_product(name="Alpha")
        variant = make_variant(product, name="Red")
        barcode = make_barcode(product)
        response = self.api.get(_detail(product.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)
        self.assertEqual(len(response.data["variants"]), 1)
        self.assertEqual(response.data["variants"][0]["id"], variant.id)
        self.assertEqual(len(response.data["barcodes"]), 1)
        self.assertEqual(response.data["barcodes"][0]["code"], barcode.code)

    def test_detail_includes_variant_option_values(self):
        product = make_product(name="Alpha")
        variant = make_variant(product, name="Red")
        attribute = make_attribute()
        option = make_option(attribute)
        VariantOptionValue.objects.create(
            variant=variant, attribute=attribute, option=option
        )
        response = self.api.get(_detail(product.id))
        values = response.data["variants"][0]["option_values"]
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0]["attribute"], attribute.id)
        self.assertEqual(values[0]["option"], option.id)

    def test_detail_includes_spec_values(self):
        product = make_product(name="Alpha")
        attribute = make_attribute(value_type="number")
        ProductSpecValue.objects.create(
            product=product, attribute=attribute, value_number=Decimal("6.7")
        )
        response = self.api.get(_detail(product.id))
        specs = response.data["spec_values"]
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["attribute"], attribute.id)
        self.assertEqual(Decimal(str(specs[0]["value_number"])), Decimal("6.7"))

    def test_detail_shows_creator_store_id(self):
        owner, store = make_store()
        product = make_product(name="Alpha", store=store, created_by=owner)
        response = self.api.get(_detail(product.id))
        self.assertEqual(response.data["created_by_store_id"], store.id)
    
    def test_detail_option_values_include_names_and_color_code(self):
        product = make_product(name="Alpha")
        variant = make_variant(product, name="Red")
        attribute = make_attribute(value_type="color")
        option = make_option(attribute, color_code="#ff0000")
        VariantOptionValue.objects.create(
            variant=variant, attribute=attribute, option=option
        )
        response = self.api.get(_detail(product.id))
        value = response.data["variants"][0]["option_values"][0]
        self.assertEqual(value["attribute_name"], attribute.name)
        self.assertEqual(value["option_label"], option.label)
        self.assertEqual(value["color_code"], "#ff0000")