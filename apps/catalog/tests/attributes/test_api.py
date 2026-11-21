from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import make_user

from apps.catalog.attributes import services
from apps.catalog.factories import client_for, items, make_staff

UNIT_VIEW = "platform.catalog.unit.view"
UNIT_MANAGE = "platform.catalog.unit.manage"
ATTR_VIEW = "platform.catalog.attribute.view"
ATTR_MANAGE = "platform.catalog.attribute.manage"

def _error_code(response):
    return response.data["error"]["code"]


class CatalogAdminApiTests(TestCase):
    def setUp(self):
        self.admin = make_staff([UNIT_VIEW, UNIT_MANAGE, ATTR_VIEW, ATTR_MANAGE])
        self.client = client_for(self.admin)
        self.unit_list = reverse("catalog-unit-list")
        self.attr_list = reverse("catalog-attribute-list")

    # ---------- دسترسی ----------

    def test_unauthenticated_gets_401(self):
        response = APIClient().get(self.unit_list)
        self.assertEqual(response.status_code, 401)

    def test_list_units_without_permission_gets_403(self):
        response = client_for(make_user()).get(self.unit_list)
        self.assertEqual(response.status_code, 403)

    def test_nonexistent_id_without_permission_gets_403(self):
        url = reverse("catalog-unit-detail", kwargs={"unit_id": 999999})
        response = client_for(make_user()).get(url)
        self.assertEqual(response.status_code, 403)

    def test_view_only_user_can_list_but_not_create(self):
        viewer = client_for(make_staff([UNIT_VIEW, ATTR_VIEW]))
        self.assertEqual(viewer.get(self.unit_list).status_code, 200)
        response = viewer.post(self.unit_list, {"code": "box", "name": "جعبه"}, format="json")
        self.assertEqual(response.status_code, 403)

    # ---------- واحد ----------

    def test_list_units_contains_seeded_units(self):
        response = self.client.get(self.unit_list)
        self.assertEqual(response.status_code, 200)
        codes = [row["code"] for row in items(response)]
        self.assertIn("kg", codes)

    def test_create_unit_ok(self):
        response = self.client.post(
            self.unit_list, {"code": "box", "name": "جعبه"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["code"], "box")

    def test_create_unit_duplicate_code_gets_400(self):
        payload = {"code": "box", "name": "جعبه"}
        self.client.post(self.unit_list, payload, format="json")
        response = self.client.post(self.unit_list, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_error_code(response), "code_already_exists")

    def test_patch_unit_code_gets_immutable_error(self):
        unit = services.create_unit(actor=self.admin, code="box", name="جعبه")
        url = reverse("catalog-unit-detail", kwargs={"unit_id": unit.pk})
        response = self.client.patch(url, {"code": "other"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_error_code(response), "immutable_field")

    def test_patch_missing_unit_gets_404(self):
        url = reverse("catalog-unit-detail", kwargs={"unit_id": 999999})
        response = self.client.patch(url, {"name": "x"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(_error_code(response), "catalog_item_not_found")

    # ---------- ویژگی ----------

    def test_create_attribute_with_unit(self):
        unit = services.create_unit(actor=self.admin, code="box", name="جعبه")
        response = self.client.post(
            self.attr_list,
            {"code": "capacity", "name": "ظرفیت", "value_type": "number", "unit_id": unit.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["unit_code"], "box")

    def test_create_attribute_with_unknown_unit_gets_400(self):
        response = self.client.post(
            self.attr_list,
            {"code": "capacity", "name": "ظرفیت", "value_type": "number", "unit_id": 999999},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_error_code(response), "catalog_validation_error")

    def test_filter_attributes_by_value_type(self):
        services.create_attribute(actor=self.admin, code="is_new", name="نو", value_type="boolean")
        services.create_attribute(actor=self.admin, code="memory", name="حافظه", value_type="select")
        response = self.client.get(self.attr_list, {"value_type": "boolean"})
        self.assertEqual(response.status_code, 200)
        rows = items(response)
        self.assertEqual([row["code"] for row in rows], ["is_new"])

    # ---------- گزینه ----------

    def test_create_and_list_options(self):
        attribute = services.create_attribute(
            actor=self.admin, code="color", name="رنگ", value_type="color"
        )
        url = reverse("catalog-option-list", kwargs={"attribute_id": attribute.pk})
        created = self.client.post(
            url, {"label": "قرمز", "color_code": "#ff0000"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["color_code"], "#FF0000")
        listed = self.client.get(url)
        self.assertEqual([row["label"] for row in items(listed)], ["قرمز"])

    def test_patch_option_value_gets_immutable_error(self):
        attribute = services.create_attribute(
            actor=self.admin, code="memory", name="حافظه", value_type="select"
        )
        option = services.create_option(actor=self.admin, attribute=attribute, label="۱۲۸")
        url = reverse(
            "catalog-option-detail",
            kwargs={"attribute_id": attribute.pk, "option_id": option.pk},
        )
        response = self.client.patch(url, {"value": "other"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_error_code(response), "immutable_field")

    def test_option_of_another_attribute_gets_404(self):
        first = services.create_attribute(
            actor=self.admin, code="memory", name="حافظه", value_type="select"
        )
        second = services.create_attribute(
            actor=self.admin, code="storage", name="فضا", value_type="select"
        )
        option = services.create_option(actor=self.admin, attribute=first, label="۱۲۸")
        url = reverse(
            "catalog-option-detail",
            kwargs={"attribute_id": second.pk, "option_id": option.pk},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)