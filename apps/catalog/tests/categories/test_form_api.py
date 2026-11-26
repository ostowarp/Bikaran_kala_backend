from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import (
    client_for,
    make_attribute,
    make_category,
    make_option,
    make_unit,
)
from apps.catalog.models import Attribute, CategoryAttribute

TYPES = Attribute.ValueType
SPEC = CategoryAttribute.Role.SPEC
VARIANT = CategoryAttribute.Role.VARIANT


def link(category, attribute, role=SPEC, **kwargs):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, role=role, **kwargs
    )


def _url(store, category_id):
    return reverse("seller-category-form", args=[store.pk, category_id])


def _ids(rows):
    return [row["attribute"]["id"] for row in rows]


def _row(rows, attribute):
    return next(row for row in rows if row["attribute"]["id"] == attribute.pk)


class SellerCategoryFormAccessTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = make_category()
        self.url = _url(self.store, self.category.pk)

    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404(self):
        response = client_for(make_user()).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_unknown_store_returns_404(self):
        response = client_for(self.owner).get(_url(self.store, self.category.pk).replace(
            f"/stores/{self.store.pk}/", "/stores/999999/"
        ))
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = client_for(member).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_view_only_member_gets_200(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        response = client_for(viewer).get(self.url)
        self.assertEqual(response.status_code, 200)


class SellerCategoryFormContentTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.parent = make_category()
        self.leaf = make_category(parent=self.parent)
        self.unit = make_unit(name="GB")
        self.ram = make_attribute(
            value_type=TYPES.SELECT, unit=self.unit, help_text="RAM size"
        )
        self.color = make_attribute(value_type=TYPES.COLOR)
        self.weight = make_attribute(value_type=TYPES.NUMBER)
        self.note = make_attribute(value_type=TYPES.TEXT)
        link(self.parent, self.ram)
        link(self.leaf, self.color, VARIANT, is_required=True)
        link(self.leaf, self.weight, is_required=True)
        link(self.leaf, self.note, is_active=False)
        self.ram_a = make_option(self.ram)
        self.ram_b = make_option(self.ram)
        self.red = make_option(self.color, color_code="#FF0000")
        self.blue = make_option(self.color, color_code="#0000FF")
        self.old = make_option(self.color, is_active=False)
        self.url = _url(self.store, self.leaf.pk)

    def get_data(self):
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_top_level_keys(self):
        data = self.get_data()
        self.assertEqual(set(data), {"category", "specs", "variants"})
        self.assertEqual(set(data["category"]), {"id", "name"})
        self.assertEqual(data["category"]["id"], self.leaf.pk)
        self.assertEqual(data["category"]["name"], self.leaf.name)

    def test_row_attribute_and_option_shape(self):
        data = self.get_data()
        row = data["variants"][0]
        self.assertEqual(set(row), {"attribute", "is_required", "options"})
        self.assertEqual(
            set(row["attribute"]),
            {"id", "name", "value_type", "unit_name", "help_text"},
        )
        self.assertEqual(set(row["options"][0]), {"id", "label", "color_code"})

    def test_unit_name_and_help_text(self):
        data = self.get_data()
        ram_row = _row(data["specs"], self.ram)
        self.assertEqual(ram_row["attribute"]["unit_name"], "GB")
        self.assertEqual(ram_row["attribute"]["help_text"], "RAM size")
        weight_row = _row(data["specs"], self.weight)
        self.assertIsNone(weight_row["attribute"]["unit_name"])
        self.assertEqual(weight_row["attribute"]["value_type"], "number")

    def test_rows_are_split_by_role_and_inherited_first(self):
        data = self.get_data()
        self.assertEqual(_ids(data["specs"]), [self.ram.pk, self.weight.pk])
        self.assertEqual(_ids(data["variants"]), [self.color.pk])
        self.assertTrue(data["variants"][0]["is_required"])
        self.assertFalse(_row(data["specs"], self.ram)["is_required"])

    def test_only_active_rows_and_options(self):
        data = self.get_data()
        shown = _ids(data["specs"]) + _ids(data["variants"])
        self.assertNotIn(self.note.pk, shown)
        options = data["variants"][0]["options"]
        self.assertEqual([o["id"] for o in options], [self.red.pk, self.blue.pk])
        self.assertEqual(
            [o["color_code"] for o in options], ["#FF0000", "#0000FF"]
        )
        ram_options = _row(data["specs"], self.ram)["options"]
        self.assertEqual(
            [o["id"] for o in ram_options], [self.ram_a.pk, self.ram_b.pk]
        )

    def test_leaf_without_attributes_has_empty_lists(self):
        empty = make_category()
        response = self.api.get(_url(self.store, empty.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["specs"], [])
        self.assertEqual(response.data["variants"], [])


class SellerCategoryFormErrorTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)

    def test_unknown_category_returns_404(self):
        response = self.api.get(_url(self.store, 999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )

    def test_inactive_category_returns_400(self):
        category = make_category(is_active=False)
        response = self.api.get(_url(self.store, category.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_category_with_children_returns_400(self):
        parent = make_category()
        make_category(parent=parent)
        response = self.api.get(_url(self.store, parent.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"]["code"], "catalog_validation_error"
        )

    def test_post_is_not_allowed(self):
        category = make_category()
        response = self.api.post(_url(self.store, category.pk), {}, format="json")
        self.assertEqual(response.status_code, 405)