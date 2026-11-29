from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.stores.models import BusinessCategory, StoreStatus
from apps.stores.profile import selectors, services

LOG_ACTION = "store.profile_updated"


def _log_count():
    return AuditLog.objects.filter(action=LOG_ACTION).count()


class StoreProfileEditApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = BusinessCategory.objects.get(slug="grocery")
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.url = f"/api/v1/stores/{self.store.id}/"

    def _patch(self, data):
        return self.client.patch(self.url, data, format="json")

    def test_patch_sets_description_and_category(self):
        r = self._patch(
            {
                "description": "فروشگاه مواد غذایی",
                "business_category_id": self.category.id,
            }
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["description"], "فروشگاه مواد غذایی")
        self.assertEqual(
            r.json()["business_category"],
            {"id": self.category.id, "name": self.category.name},
        )
        self.store.refresh_from_db()
        self.assertEqual(self.store.business_category_id, self.category.id)

    def test_patch_can_clear_category(self):
        self.store.business_category = self.category
        self.store.save()
        r = self._patch({"business_category_id": None})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["business_category"])
        self.store.refresh_from_db()
        self.assertIsNone(self.store.business_category_id)

    def test_inactive_category_is_rejected(self):
        self.category.is_active = False
        self.category.save()
        r = self._patch({"business_category_id": self.category.id})
        self.assertEqual(r.status_code, 400)
        self.store.refresh_from_db()
        self.assertIsNone(self.store.business_category_id)

    def test_missing_category_is_rejected(self):
        r = self._patch({"business_category_id": 999999})
        self.assertEqual(r.status_code, 400)

    def test_unknown_field_is_rejected(self):
        r = self._patch({"status": "active"})
        self.assertEqual(r.status_code, 400)
        self.store.refresh_from_db()
        self.assertEqual(self.store.status, StoreStatus.PENDING)

    def test_too_long_description_is_rejected(self):
        r = self._patch({"description": "ا" * 1001})
        self.assertEqual(r.status_code, 400)

    def test_new_store_shows_empty_profile_fields(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["logo"])
        self.assertEqual(r.json()["description"], "")
        self.assertIsNone(r.json()["business_category"])

    def test_list_shows_category(self):
        self.store.business_category = self.category
        self.store.save()
        r = self.client.get("/api/v1/stores/")
        self.assertEqual(r.status_code, 200)
        item = next(i for i in r.json() if i["id"] == self.store.id)
        self.assertEqual(item["business_category"]["id"], self.category.id)

    def test_real_change_writes_one_log(self):
        self._patch({"description": "توضیح تازه"})
        self.assertEqual(_log_count(), 1)

    def test_no_change_writes_no_log(self):
        r = self._patch({"name": self.store.name})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(_log_count(), 0)


class StoreUpdateServiceTests(TestCase):
    def test_unknown_field_raises_value_error(self):
        owner, store = make_store()
        with self.assertRaises(ValueError):
            services.update_store(actor=owner, store=store, status="active")
        store.refresh_from_db()
        self.assertEqual(store.status, StoreStatus.PENDING)


class StoreSelectorTests(TestCase):
    def test_list_loads_business_category_without_extra_queries(self):
        owner, store = make_store()
        store.business_category = BusinessCategory.objects.get(slug="grocery")
        store.save()
        stores = list(selectors.get_stores_for_user(owner))
        self.assertEqual(len(stores), 1)
        with self.assertNumQueries(0):
            self.assertEqual(stores[0].business_category.slug, "grocery")
