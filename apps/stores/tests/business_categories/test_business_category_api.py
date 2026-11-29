from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import make_store
from apps.stores.models import BusinessCategory


class BusinessCategoryListApiTests(TestCase):
    def setUp(self):
        self.owner, _ = make_store()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.url = reverse("business-category-list")

    def test_unauthenticated_is_401(self):
        r = APIClient().get(self.url)
        self.assertEqual(r.status_code, 401)

    def test_returns_all_active_as_plain_list(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.json(), list)
        active_ids = set(
            BusinessCategory.objects.filter(is_active=True).values_list(
                "id", flat=True
            )
        )
        self.assertEqual({item["id"] for item in r.json()}, active_ids)

    def test_inactive_category_is_hidden(self):
        BusinessCategory.objects.filter(slug="grocery").update(is_active=False)
        slugs = [item["slug"] for item in self.client.get(self.url).json()]
        self.assertNotIn("grocery", slugs)

    def test_order_follows_sort_order_then_id(self):
        BusinessCategory.objects.create(name="ب‌تست", slug="b-test", sort_order=998)
        BusinessCategory.objects.create(name="الف‌تست", slug="a-test", sort_order=997)
        slugs = [item["slug"] for item in self.client.get(self.url).json()]
        self.assertEqual(slugs[-3:], ["a-test", "b-test", "other"])

    def test_each_item_has_only_id_name_slug(self):
        item = self.client.get(self.url).json()[0]
        self.assertEqual(set(item), {"id", "name", "slug"})

    def test_post_is_not_allowed(self):
        r = self.client.post(self.url, {}, format="json")
        self.assertEqual(r.status_code, 405)
