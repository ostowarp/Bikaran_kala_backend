from django.test import TestCase

from apps.access.factories import make_user
from apps.catalog.factories import (
    client_for,
    make_attribute,
    make_category,
    make_option,
    make_staff,
)
from apps.catalog.models import Attribute, CatalogProduct, CategoryAttribute
from apps.catalog.products import services as product_services

PRODUCTS = "/api/v1/admin/catalog/products/"
VIEW = "platform.catalog.product.view"
UPDATE = "platform.catalog.product.update"
Kind = Attribute.ValueType


def _url(product_id):
    return f"{PRODUCTS}{product_id}/specs/"


def _link(category, attribute, role=CategoryAttribute.Role.SPEC):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, role=role
    )


def _rows(response):
    """spec_values پاسخ را به شکل {شناسه ویژگی: [ردیف‌ها]} درمی‌آورد."""
    result = {}
    for row in response.data["spec_values"]:
        result.setdefault(row["attribute"], []).append(row)
    return result


class ProductSpecsApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.category = make_category()
        self.screen = make_attribute(value_type=Kind.NUMBER)
        self.five_g = make_attribute(value_type=Kind.BOOLEAN)
        self.note = make_attribute(value_type=Kind.TEXT)
        self.os = make_attribute(value_type=Kind.SELECT)
        self.features = make_attribute(value_type=Kind.MULTI_SELECT)
        for attribute in (
            self.screen,
            self.five_g,
            self.note,
            self.os,
            self.features,
        ):
            _link(self.category, attribute)
        self.android = make_option(self.os)
        self.ios = make_option(self.os)
        self.nfc = make_option(self.features)
        self.wifi = make_option(self.features)
        self.product = product_services.create_product(
            actor=make_user(), store=None, name="Alpha", category=self.category
        )

    def put(self, specs, product_id=None, api=None):
        api = api or self.api
        return api.put(
            _url(product_id or self.product.pk), {"specs": specs}, format="json"
        )

    def test_requires_update_permission(self):
        view_only = client_for(make_staff([VIEW]))
        response = self.put({}, api=view_only)
        self.assertEqual(response.status_code, 403)

    def test_sets_number_boolean_and_text(self):
        response = self.put(
            {
                str(self.screen.pk): 6.7,
                str(self.five_g.pk): True,
                str(self.note.pk): "hello",
            }
        )
        self.assertEqual(response.status_code, 200)
        rows = _rows(response)
        self.assertAlmostEqual(float(rows[self.screen.pk][0]["value_number"]), 6.7)
        self.assertIs(rows[self.five_g.pk][0]["value_boolean"], True)
        self.assertEqual(rows[self.note.pk][0]["value_text"], "hello")

    def test_sets_select_and_multi_select(self):
        response = self.put(
            {
                str(self.os.pk): self.android.pk,
                str(self.features.pk): [self.nfc.pk, self.wifi.pk],
            }
        )
        self.assertEqual(response.status_code, 200)
        rows = _rows(response)
        self.assertEqual(rows[self.os.pk][0]["option"], self.android.pk)
        self.assertEqual(
            {row["option"] for row in rows[self.features.pk]},
            {self.nfc.pk, self.wifi.pk},
        )

    def test_response_is_full_product_detail(self):
        response = self.put({str(self.screen.pk): 5})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.product.pk)
        for key in ("variants", "spec_values", "barcodes"):
            self.assertIn(key, response.data)

    def test_null_clears_value(self):
        self.put({str(self.screen.pk): 6.7})
        response = self.put({str(self.screen.pk): None})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.screen.pk, _rows(response))

    def test_unlisted_attributes_are_untouched(self):
        self.put({str(self.screen.pk): 6.7})
        response = self.put({str(self.five_g.pk): False})
        self.assertEqual(response.status_code, 200)
        rows = _rows(response)
        self.assertIn(self.screen.pk, rows)
        self.assertIs(rows[self.five_g.pk][0]["value_boolean"], False)

    def test_empty_specs_is_noop(self):
        response = self.put({})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["spec_values"], [])

    def test_attribute_outside_category_rejected(self):
        other = make_attribute(value_type=Kind.NUMBER)
        response = self.put({str(other.pk): 5})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_variant_role_attribute_rejected(self):
        attribute = make_attribute(value_type=Kind.NUMBER)
        _link(self.category, attribute, role=CategoryAttribute.Role.VARIANT)
        response = self.put({str(attribute.pk): 5})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_option_of_other_attribute_rejected(self):
        foreign = make_option(make_attribute(value_type=Kind.SELECT))
        response = self.put({str(self.os.pk): foreign.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_too_many_decimals_rejected(self):
        response = self.put({str(self.screen.pk): 1.23456})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )
        self.assertFalse(self.product.spec_values.exists())

    def test_unknown_attribute_id_rejected(self):
        response = self.put({"999999": 5})
        self.assertEqual(response.status_code, 400)

    def test_unknown_option_id_rejected(self):
        response = self.put({str(self.os.pk): 999999})
        self.assertEqual(response.status_code, 400)

    def test_unknown_product_returns_404(self):
        response = self.put({}, product_id=999999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_product_without_category_rejected(self):
        bare = product_services.create_product(
            actor=make_user(), store=None, name="NoCategory"
        )
        response = self.put({str(self.screen.pk): 5}, product_id=bare.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_unknown_field_rejected(self):
        response = self.api.put(
            _url(self.product.pk), {"specs": {}, "other": 1}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_specs_key_required(self):
        response = self.api.put(_url(self.product.pk), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_wrong_value_type_rejected(self):
        cases = {
            self.five_g.pk: "yes",
            self.note.pk: 5,
        }
        for attribute_id, value in cases.items():
            with self.subTest(attribute_id=attribute_id):
                response = self.put({str(attribute_id): value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.data["error"]["code"], "catalog_validation_error"
                )

    def test_admin_can_edit_approved_product(self):
        CatalogProduct.objects.filter(pk=self.product.pk).update(
            status=CatalogProduct.Status.APPROVED
        )
        response = self.put({str(self.screen.pk): 6})
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.screen.pk, _rows(response))

    def test_get_is_not_allowed(self):
        response = self.api.get(_url(self.product.pk))
        self.assertEqual(response.status_code, 405)