from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.access.factories import make_store
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase, _png
from apps.catalog.tests.marketplace.base import make_active_store
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import BusinessCategory, Store, StoreStatus


def _url(slug):
    return reverse("store-public-detail", kwargs={"slug": slug})


class PublicStoreApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner, self.store = make_active_store()
        self.client = APIClient()
        self.url = _url(self.store.slug)

    def test_active_store_is_visible_without_login(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["name"], self.store.name)
        self.assertEqual(r.json()["slug"], self.store.slug)
        self.assertIsNone(r.json()["logo"])
        self.assertEqual(r.json()["description"], "")
        self.assertIsNone(r.json()["business_category"])

    def test_response_has_only_allowed_keys(self):
        r = self.client.get(self.url)
        self.assertEqual(
            set(r.json()),
            {"name", "slug", "logo", "description", "business_category"},
        )

    def test_private_data_is_not_leaked(self):
        Store.objects.filter(pk=self.store.pk).update(
            address="خیابان آزمایشی شماره ۱۲۳", phone_number="09121234567"
        )
        body = str(self.client.get(self.url).json())
        self.assertNotIn("09121234567", body)
        self.assertNotIn("خیابان", body)

    def test_category_is_shown(self):
        category = BusinessCategory.objects.get(slug="grocery")
        Store.objects.filter(pk=self.store.pk).update(business_category=category)
        r = self.client.get(self.url)
        self.assertEqual(
            r.json()["business_category"],
            {"id": category.id, "name": category.name},
        )

    def test_pending_store_is_404(self):
        _, pending = make_store()
        r = self.client.get(_url(pending.slug))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_suspended_store_is_404(self):
        Store.objects.filter(pk=self.store.pk).update(status=StoreStatus.SUSPENDED)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_store_of_inactive_seller_is_404(self):
        Seller.objects.filter(pk=self.store.seller_id).update(
            status=SellerStatus.SUSPENDED
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_unknown_slug_is_404(self):
        self.assertEqual(self.client.get(_url("no-such-store")).status_code, 404)

    def test_persian_slug_works(self):
        Store.objects.filter(pk=self.store.pk).update(slug="فروشگاه-من")
        r = self.client.get(_url("فروشگاه-من"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["slug"], "فروشگاه-من")

    def test_bad_token_does_not_block_access(self):
        r = self.client.get(self.url, HTTP_AUTHORIZATION="Bearer garbage")
        self.assertEqual(r.status_code, 200)

    def test_post_is_not_allowed(self):
        r = self.client.post(self.url, {}, format="json")
        self.assertEqual(r.status_code, 405)

    def test_throttle_returns_429(self):
        rates = {"marketplace_read": "3/min"}
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, rates):
            for _ in range(3):
                self.assertEqual(self.client.get(self.url).status_code, 200)
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()["error"]["code"], "throttled")


class PublicStoreLogoTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.owner, self.store = make_active_store()

    def test_logo_address_is_shown(self):
        self.store.logo.save("x.png", _png(), save=True)
        r = APIClient().get(_url(self.store.slug))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["logo"].startswith("/media/stores/logos/"))
