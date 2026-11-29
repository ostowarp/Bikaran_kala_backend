from django.urls import reverse
from rest_framework.test import APIClient

from .base import MarketplaceTestBase

LIMIT = 120


class MarketplaceThrottleTests(MarketplaceTestBase):
    def _exhaust(self, client, url):
        for _ in range(LIMIT):
            self.assertEqual(client.get(url).status_code, 200)

    def _assert_throttled(self, response):
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "throttled")

    def test_list_is_throttled_after_limit(self):
        client = APIClient()
        url = reverse("marketplace-product-list")
        self._exhaust(client, url)
        self._assert_throttled(client.get(url))

    def test_detail_is_throttled_after_limit(self):
        product, _variant = self.listed_product()
        client = APIClient()
        url = reverse("marketplace-product-detail", args=[product.pk])
        self._exhaust(client, url)
        self._assert_throttled(client.get(url))

    def test_filters_are_throttled_after_limit(self):
        client = APIClient()
        url = reverse("marketplace-filters")
        self._exhaust(client, url)
        self._assert_throttled(client.get(url))

    def test_endpoints_share_one_counter(self):
        client = APIClient()
        self._exhaust(client, reverse("marketplace-product-list"))
        self._assert_throttled(client.get(reverse("marketplace-filters")))

    def test_limit_is_per_ip(self):
        first = APIClient(REMOTE_ADDR="10.0.0.1")
        second = APIClient(REMOTE_ADDR="10.0.0.2")
        url = reverse("marketplace-product-list")
        self._exhaust(first, url)
        self._assert_throttled(first.get(url))
        self.assertEqual(second.get(url).status_code, 200)