from django.test import TestCase

from apps.catalog.factories import client_for, make_staff

UNITS_URL = "/api/v1/admin/catalog/units/"
ATTRIBUTES_URL = "/api/v1/admin/catalog/attributes/"
OPTIONS_URL = "/api/v1/admin/catalog/attributes/999999/options/"


class UnitPermissionIsolationTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff(["platform.catalog.unit.manage"]))

    def test_unit_staff_can_use_units_api(self):
        self.assertEqual(self.client_.get(UNITS_URL).status_code, 200)

    def test_unit_staff_cannot_use_attributes_api(self):
        self.assertEqual(self.client_.get(ATTRIBUTES_URL).status_code, 403)
        self.assertEqual(self.client_.post(ATTRIBUTES_URL, {}, format="json").status_code, 403)
        self.assertEqual(self.client_.get(OPTIONS_URL).status_code, 403)


class AttributePermissionIsolationTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff(["platform.catalog.attribute.manage"]))

    def test_attribute_staff_can_use_attributes_api(self):
        self.assertEqual(self.client_.get(ATTRIBUTES_URL).status_code, 200)
        # مجوز قبول شد؛ چون id وجود ندارد 404 می‌گیرد (نه 403)
        self.assertEqual(self.client_.get(OPTIONS_URL).status_code, 404)

    def test_attribute_staff_cannot_use_units_api(self):
        self.assertEqual(self.client_.get(UNITS_URL).status_code, 403)
        self.assertEqual(self.client_.post(UNITS_URL, {}, format="json").status_code, 403)


class OldCategoryPermissionTests(TestCase):
    def test_category_permission_no_longer_opens_units_or_attributes(self):
        client = client_for(
            make_staff(["platform.catalog.category.view", "platform.catalog.category.manage"])
        )
        self.assertEqual(client.get(UNITS_URL).status_code, 403)
        self.assertEqual(client.get(ATTRIBUTES_URL).status_code, 403)


class ViewOnlyUnitStaffTests(TestCase):
    def test_view_permission_cannot_write(self):
        client = client_for(make_staff(["platform.catalog.unit.view"]))
        self.assertEqual(client.get(UNITS_URL).status_code, 200)
        self.assertEqual(client.post(UNITS_URL, {}, format="json").status_code, 403)