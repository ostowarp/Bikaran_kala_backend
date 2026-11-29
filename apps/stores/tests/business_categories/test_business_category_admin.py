from django.contrib import admin
from django.test import RequestFactory, TestCase

from apps.stores.admin import BusinessCategoryAdmin
from apps.stores.models import BusinessCategory


class BusinessCategoryAdminTests(TestCase):
    def setUp(self):
        self.model_admin = admin.site._registry[BusinessCategory]
        self.request = RequestFactory().get("/")

    def test_is_registered_in_admin(self):
        self.assertTrue(admin.site.is_registered(BusinessCategory))
        self.assertIsInstance(self.model_admin, BusinessCategoryAdmin)

    def test_delete_is_not_allowed(self):
        category = BusinessCategory.objects.get(slug="other")

        self.assertFalse(self.model_admin.has_delete_permission(self.request))
        self.assertFalse(
            self.model_admin.has_delete_permission(self.request, category)
        )

    def test_list_shows_active_flag(self):
        self.assertIn("is_active", self.model_admin.list_display)
