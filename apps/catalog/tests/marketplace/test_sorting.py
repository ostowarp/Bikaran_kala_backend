from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.factories import make_category
from apps.catalog.models import CatalogProduct
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import StorePricingSettings

from .base import MarketplaceTestBase, make_active_store


class MarketplaceSortingTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-product-list")

    def product_at(self, price, *, category=None, **offer_values):
        """کالای قابل نمایش با یک پیشنهاد در همین فروشگاه."""
        product, variant = self.listed_product(category, offer=False)
        self.offer(variant, price=price, **offer_values)
        return product

    def set_age(self, product, days):
        CatalogProduct.objects.filter(pk=product.pk).update(
            created_at=timezone.now() - timedelta(days=days)
        )

    def three_products(self):
        """ترتیب id: a, b, c. جدیدترین: c, a, b. ارزان‌ترین: b, c, a. گران‌ترین: a, c, b."""
        a = self.product_at("300000")
        b = self.product_at("100000")
        c = self.product_at("200000")
        self.set_age(a, 2)
        self.set_age(b, 3)
        self.set_age(c, 1)
        return a, b, c

    def listing(self, **params):
        response = self.api.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response.data["results"]

    def order(self, **params):
        return [row["id"] for row in self.listing(**params)]

    def test_default_order_is_newest(self):
        a, b, c = self.three_products()
        self.assertEqual(self.order(), [c.pk, a.pk, b.pk])

    def test_explicit_newest_matches_default(self):
        a, b, c = self.three_products()
        self.assertEqual(self.order(sort="newest"), [c.pk, a.pk, b.pk])

    def test_blank_sort_is_ignored(self):
        a, b, c = self.three_products()
        self.assertEqual(self.order(sort=""), [c.pk, a.pk, b.pk])

    def test_cheapest_orders_ascending(self):
        a, b, c = self.three_products()
        self.assertEqual(self.order(sort="cheapest"), [b.pk, c.pk, a.pk])

    def test_expensive_orders_descending(self):
        a, b, c = self.three_products()
        self.assertEqual(self.order(sort="expensive"), [a.pk, c.pk, b.pk])

    def test_expensive_still_uses_the_lowest_offer_price(self):
        product, variant = self.listed_product(offer=False)
        self.offer(variant, price="90000")
        _, other_store = make_active_store()
        self.offer(variant, other_store, price="500000")
        single = self.product_at("200000")
        self.assertEqual(self.order(sort="cheapest"), [product.pk, single.pk])
        self.assertEqual(self.order(sort="expensive"), [single.pk, product.pk])
        row = self.listing(sort="cheapest")[0]
        self.assertEqual(row["min_price_rial"], "90000")

    def test_equal_prices_are_ordered_by_id(self):
        first = self.product_at("100000")
        second = self.product_at("100000")
        self.assertEqual(self.order(sort="cheapest"), [first.pk, second.pk])
        self.assertEqual(self.order(sort="expensive"), [first.pk, second.pk])

    def test_hidden_offer_price_is_ignored(self):
        product, variant = self.listed_product(offer=False)
        self.offer(variant, price="200000")
        _, other_store = make_active_store()
        self.offer(variant, other_store, price="50000", online_enabled=False)
        other = self.product_at("100000")
        self.assertEqual(self.order(sort="cheapest"), [other.pk, product.pk])
        rows = {row["id"]: row for row in self.listing(sort="cheapest")}
        self.assertEqual(rows[product.pk]["min_price_rial"], "200000")

    def test_foreign_currency_is_sorted_by_rounded_rial(self):
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("1000"))
        foreign = self.product_at("150.5", currency=currency)
        base = self.product_at("150400")
        self.assertEqual(self.order(sort="cheapest"), [foreign.pk, base.pk])
        rows = {row["id"]: row for row in self.listing(sort="cheapest")}
        self.assertEqual(rows[foreign.pk]["min_price_rial"], "150000")
        self.assertEqual(rows[base.pk]["min_price_rial"], "150400")

    def test_store_rounding_unit_is_used(self):
        StorePricingSettings.objects.create(store=self.store, rounding_unit=100)
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("1000"))
        product = self.product_at("150.55", currency=currency)
        rows = {row["id"]: row for row in self.listing()}
        self.assertEqual(rows[product.pk]["min_price_rial"], "150500")

    def test_card_and_detail_show_the_same_min_price(self):
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("1000"))
        product, variant = self.listed_product(offer=False)
        self.offer(variant, price="3.5", currency=currency)
        _, other_store = make_active_store()
        StorePricingSettings.objects.create(store=other_store, rounding_unit=2000)
        self.offer(variant, other_store, price="3.5", currency=currency)
        card = self.listing()[0]
        detail = self.api.get(
            reverse("marketplace-product-detail", args=[product.pk])
        ).data
        prices = {offer["price_rial"] for offer in detail["variants"][0]["offers"]}
        self.assertEqual(prices, {"3000", "2000"})
        self.assertEqual(card["min_price_rial"], "2000")
        self.assertEqual(detail["min_price_rial"], "2000")

    def test_card_has_min_price_as_rial_string(self):
        self.product_at("100000")
        row = self.listing()[0]
        self.assertEqual(row["min_price_rial"], "100000")

    def test_sort_combines_with_category_filter(self):
        category = make_category()
        expensive = self.product_at("300000", category=category)
        cheap = self.product_at("100000", category=category)
        self.product_at("50000")
        self.assertEqual(
            self.order(sort="cheapest", category_id=category.pk),
            [cheap.pk, expensive.pk],
        )

    def test_popular_is_not_available_yet(self):
        response = self.api.get(self.url, {"sort": "popular"})
        self.assertEqual(response.status_code, 400)

    def test_unknown_sort_gives_400(self):
        for value in ("price", "CHEAPEST", "cheapest,expensive", "-created_at", "1"):
            with self.subTest(value=value):
                response = self.api.get(self.url, {"sort": value})
                self.assertEqual(response.status_code, 400)