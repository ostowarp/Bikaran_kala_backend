from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase

from apps.stores.admin import StoreAdmin
from apps.stores.models import Store


class StoreAdminStampTests(TestCase):
    def setUp(self):
        self.model_admin = admin.site._registry[Store]
        self.request = RequestFactory().get("/")
        self.request.user = AnonymousUser()

    def test_store_admin_is_registered(self):
        self.assertIsInstance(self.model_admin, StoreAdmin)

    def test_stamp_is_not_in_admin_fields(self):
        self.assertNotIn("stamp", self.model_admin.get_fields(self.request))

    def test_stamp_is_not_in_admin_form(self):
        form_class = self.model_admin.get_form(self.request)
        self.assertNotIn("stamp", form_class.base_fields)
        self.assertIn("logo", form_class.base_fields)
