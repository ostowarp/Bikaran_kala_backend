from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.catalog.brands import services
from apps.catalog.factories import items


class SellerBrandListApiTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.api = APIClient()
        self.api.force_authenticate(user=make_user())
        self.url = reverse("seller-brand-list")

    def _make(self, name, slug, **extra):
        return services.create_brand(actor=self.actor, name=name, slug=slug, **extra)

    def _names(self, response):
        return [row["name"] for row in items(response)]

    def test_requires_login(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_logged_in_user_sees_only_active_brands(self):
        self._make("Active", "active")
        self._make("Hidden", "hidden", is_active=False)
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._names(response), ["Active"])

    def test_search_filters_by_name_case_insensitive(self):
        self._make("Samsung", "samsung")
        self._make("Apple", "apple")
        response = self.api.get(self.url, {"search": "SAM"})
        self.assertEqual(self._names(response), ["Samsung"])

    def test_search_works_with_persian_name(self):
        self._make("سامسونگ", "samsung-fa")
        self._make("اپل", "apple-fa")
        response = self.api.get(self.url, {"search": "سام"})
        self.assertEqual(self._names(response), ["سامسونگ"])

    def test_search_without_match_returns_empty_list(self):
        self._make("Samsung", "samsung")
        response = self.api.get(self.url, {"search": "zzz"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._names(response), [])

    def test_blank_search_returns_all_active_brands(self):
        self._make("Samsung", "samsung")
        self._make("Apple", "apple")
        response = self.api.get(self.url, {"search": "  "})
        self.assertEqual(sorted(self._names(response)), ["Apple", "Samsung"])