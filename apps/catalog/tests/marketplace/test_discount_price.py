from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APIClient

from apps.catalog.models import StoreCategory, StoreProductCategory
from apps.discounts.models import Discount
from apps.discounts.price_queries import apply_percent
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import StorePricingSettings

from .base import MarketplaceTestBase, make_active_store

Channel = Discount.Channel


class MarketplaceDiscountPriceTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.list_url = reverse("marketplace-product-list")

    def discount(self, target, percent=10, **values):
        """تخفیف روی یک کالای فروشگاه یا یک دستهٔ فروشگاه (از روی نوع هدف)."""
        is_category = isinstance(target, StoreCategory)
        values["store_category" if is_category else "store_product"] = target
        values.setdefault("store", target.store)
        values.setdefault("created_by", self.owner)
        return Discount.objects.create(percent=percent, **values)

    def shelf_with(self, offer, name="Shelf"):
        shelf = StoreCategory.objects.create(store=offer.store, name=name)
        StoreProductCategory.objects.create(store_product=offer, store_category=shelf)
        return shelf

    def product_at(self, price):
        """کالای تازهٔ قابل نمایش با یک پیشنهاد؛ (کالا، پیشنهاد)."""
        product, variant = self.listed_product(offer=False)
        return product, self.offer(variant, price=price)

    def card(self):
        rows = self.api.get(self.list_url).data["results"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def detail(self):
        response = self.api.get(f"{self.list_url}{self.product.pk}/")
        self.assertEqual(response.status_code, 200)
        return response.data

    def order(self, sort):
        rows = self.api.get(self.list_url, {"sort": sort}).data["results"]
        return [row["id"] for row in rows]

    def assert_no_discount(self, data):
        self.assertIsNone(data["price_before_discount_rial"])
        self.assertIsNone(data["discount_percent"])
        self.assertIsNone(data["discount_ends_at"])

    def test_card_without_discount_has_null_fields(self):
        self.offer(price="100000")
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_product_discount_lowers_card_price(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "90000")
        self.assertEqual(card["price_before_discount_rial"], "100000")
        self.assertEqual(card["discount_percent"], 10)
        self.assertIsNone(card["discount_ends_at"])

    def test_discount_is_rounded_down_in_rial(self):
        offer = self.offer(price="12345")
        self.discount(offer, 10)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "11111")
        self.assertEqual(card["price_before_discount_rial"], "12345")

    def test_category_discount_applies_to_its_products(self):
        offer = self.offer(price="100000")
        self.discount(self.shelf_with(offer), 20)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "80000")
        self.assertEqual(card["discount_percent"], 20)

    def test_category_without_the_product_is_ignored(self):
        offer = self.offer(price="100000")
        shelf = StoreCategory.objects.create(store=offer.store, name="Empty")
        self.discount(shelf, 20)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_highest_percent_wins(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10)
        self.discount(self.shelf_with(offer), 30)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "70000")
        self.assertEqual(card["discount_percent"], 30)

    def test_inactive_discount_is_ignored(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10, is_active=False)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_future_discount_is_ignored(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10, starts_at=timezone.now() + timedelta(days=1))
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_expired_discount_is_ignored(self):
        offer = self.offer(price="100000")
        now = timezone.now()
        self.discount(
            offer,
            10,
            starts_at=now - timedelta(days=2),
            ends_at=now - timedelta(days=1),
        )
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_store_online_channel_is_ignored(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10, channel=Channel.STORE_ONLINE)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "100000")
        self.assert_no_discount(card)

    def test_marketplace_channel_applies(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10, channel=Channel.MARKETPLACE)
        self.assertEqual(self.card()["min_price_rial"], "90000")

    def test_all_channel_applies(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10, channel=Channel.ALL)
        self.assertEqual(self.card()["min_price_rial"], "90000")

    def test_discount_of_another_store_does_not_apply(self):
        _owner, other = make_active_store()
        self.offer(price="100000")
        foreign = self.offer(store=other, price="120000")
        self.discount(foreign, 50)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "60000")
        offers = {
            row["store"]["id"]: row
            for row in self.detail()["variants"][0]["offers"]
        }
        self.assertEqual(offers[self.store.pk]["price_rial"], "100000")
        self.assertIsNone(offers[self.store.pk]["discount_percent"])
        self.assertEqual(offers[other.pk]["price_rial"], "60000")
        self.assertEqual(offers[other.pk]["discount_percent"], 50)

    def test_card_shows_discount_of_the_cheapest_offer(self):
        _owner, other = make_active_store()
        discounted = self.offer(price="100000")
        self.offer(store=other, price="95000")
        self.discount(discounted, 10)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "90000")
        self.assertEqual(card["price_before_discount_rial"], "100000")
        self.assertEqual(card["discount_percent"], 10)

    def test_cheaper_undiscounted_offer_hides_discount_fields(self):
        _owner, other = make_active_store()
        discounted = self.offer(price="100000")
        self.offer(store=other, price="80000")
        self.discount(discounted, 10)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "80000")
        self.assert_no_discount(card)

    def test_end_time_is_returned(self):
        offer = self.offer(price="100000")
        ends = timezone.now() + timedelta(days=2)
        self.discount(offer, 10, ends_at=ends)
        card = self.card()
        self.assertEqual(parse_datetime(card["discount_ends_at"]), ends)
        detail_offer = self.detail()["variants"][0]["offers"][0]
        self.assertEqual(parse_datetime(detail_offer["discount_ends_at"]), ends)

    def test_cheapest_sort_uses_final_price(self):
        discounted, discounted_offer = self.product_at("100000")
        plain, _plain_offer = self.product_at("70000")
        self.discount(discounted_offer, 50)
        self.assertEqual(self.order("cheapest"), [discounted.pk, plain.pk])

    def test_expensive_sort_uses_final_price(self):
        discounted, discounted_offer = self.product_at("100000")
        plain, _plain_offer = self.product_at("70000")
        self.discount(discounted_offer, 50)
        self.assertEqual(self.order("expensive"), [plain.pk, discounted.pk])

    def test_foreign_currency_discount_uses_rial_amount(self):
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("123456"))
        StorePricingSettings.objects.create(store=self.store, rounding_unit=100)
        offer = self.offer(price="10", currency=currency)
        self.discount(offer, 15)
        card = self.card()
        self.assertEqual(card["min_price_rial"], "1049325")
        self.assertEqual(card["price_before_discount_rial"], "1234500")
        detail_offer = self.detail()["variants"][0]["offers"][0]
        self.assertEqual(detail_offer["price_rial"], "1049325")
        self.assertEqual(detail_offer["price_before_discount_rial"], "1234500")

    def test_detail_offer_has_discount_fields(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10)
        detail_offer = self.detail()["variants"][0]["offers"][0]
        self.assertEqual(detail_offer["price_rial"], "90000")
        self.assertEqual(detail_offer["price_before_discount_rial"], "100000")
        self.assertEqual(detail_offer["discount_percent"], 10)
        self.assertIsNone(detail_offer["discount_ends_at"])

    def test_detail_offer_without_discount_has_null_fields(self):
        self.offer(price="100000")
        detail_offer = self.detail()["variants"][0]["offers"][0]
        self.assertEqual(detail_offer["price_rial"], "100000")
        self.assert_no_discount(detail_offer)

    def test_detail_product_has_cheapest_offer_discount(self):
        offer = self.offer(price="100000")
        self.discount(offer, 10)
        detail = self.detail()
        self.assertEqual(detail["min_price_rial"], "90000")
        self.assertEqual(detail["price_before_discount_rial"], "100000")
        self.assertEqual(detail["discount_percent"], 10)

    def test_detail_category_discount(self):
        offer = self.offer(price="100000")
        self.discount(self.shelf_with(offer), 25)
        detail_offer = self.detail()["variants"][0]["offers"][0]
        self.assertEqual(detail_offer["price_rial"], "75000")
        self.assertEqual(detail_offer["discount_percent"], 25)

    def test_listing_query_count_does_not_grow_with_discounts(self):
        self.offer(price="100000")
        self.api.get(self.list_url)
        with CaptureQueriesContext(connection) as before:
            self.api.get(self.list_url)
        for price in ("50000", "60000", "70000"):
            _product, offer = self.product_at(price)
            self.discount(offer, 20)
            self.discount(self.shelf_with(offer, name=f"Shelf {price}"), 30)
        with CaptureQueriesContext(connection) as after:
            response = self.api.get(self.list_url)
        self.assertEqual(response.data["count"], 4)
        self.assertEqual(len(after), len(before))

    def test_apply_percent_floors_the_discount(self):
        self.assertEqual(apply_percent(Decimal("12345"), 10), Decimal("11111"))

    def test_apply_percent_without_percent_keeps_amount(self):
        self.assertEqual(apply_percent(Decimal("12345"), None), Decimal("12345"))
        self.assertEqual(apply_percent(Decimal("12345"), 0), Decimal("12345"))