from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import Brand, Category, PriceKind, ProductImage
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import StorePricingSettings

from .base import MISSING_ID, MarketplaceTestBase, Status, make_active_store


CARD_FIELDS = {
    "id",
    "name",
    "english_name",
    "brand",
    "category",
    "main_image",
    "store_count",
    "min_price_rial",
    "price_before_discount_rial",
    "discount_percent",
    "discount_ends_at",
}


class MarketplaceApiTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.list_url = reverse("marketplace-product-list")

    def detail_url(self, pk=None):
        return reverse(
            "marketplace-product-detail",
            args=[self.product.pk if pk is None else pk],
        )

    def photo(self, name, **values):
        return ProductImage.objects.create(
            product=self.product, image=f"products/images/{name}.png", **values
        )

    def test_list_is_public_and_returns_paginated_cards(self):
        self.offer()
        response = self.api.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(set(row), CARD_FIELDS)
        self.assertEqual(row["id"], self.product.pk)
        self.assertEqual(row["store_count"], 1)
        self.assertIsNone(row["main_image"])

    def test_card_returns_brand_category_and_main_image(self):
        brand = Brand.objects.create(
            name="Example", slug="example", logo="brands/logos/example.png"
        )
        category = Category.objects.create(name="Clothes", slug="clothes")
        self.product.brand = brand
        self.product.category = category
        self.product.save(update_fields=["brand", "category"])
        self.photo("other")
        main = self.photo("cover", is_main=True)
        self.offer()
        row = self.api.get(self.list_url).data["results"][0]
        self.assertEqual(
            row["brand"],
            {"id": brand.pk, "name": brand.name, "slug": brand.slug, "logo": brand.logo.url},
        )
        self.assertEqual(
            row["category"],
            {"id": category.pk, "name": category.name, "slug": category.slug},
        )
        self.assertEqual(row["main_image"], main.image.url)

    def test_detail_returns_only_public_fields_and_sale_price_in_rial(self):
        item = self.offer(price="135790", sku="PRIVATE-SKU")
        self.set_price(item, "50000", kind=PriceKind.PURCHASE)
        self.set_price(item, "80000", kind=PriceKind.WHOLESALE)
        response = self.api.get(self.detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data), CARD_FIELDS | {"description", "spec_values", "images", "variants"}
        )
        variant = response.data["variants"][0]
        self.assertEqual(
            set(variant), {"id", "name", "is_default", "option_values", "offers"}
        )
        self.assertEqual(
            variant["offers"],
            [{
                "store": {
                    "id": self.store.pk,
                    "name": self.store.name,
                    "slug": self.store.slug,
                },
                "price_rial": "135790",
                "price_before_discount_rial": None,
                "discount_percent": None,
                "discount_ends_at": None,
            }],
        )

    def test_invalid_bearer_does_not_block_public_reads(self):
        self.offer()
        self.api.credentials(HTTP_AUTHORIZATION="Bearer not-a-valid-token")
        self.assertEqual(self.api.get(self.list_url).status_code, 200)
        self.assertEqual(self.api.get(self.detail_url()).status_code, 200)

    def test_write_methods_are_not_supported(self):
        self.offer()
        for method, url in (
            ("post", self.list_url),
            ("put", self.detail_url()),
            ("patch", self.detail_url()),
            ("delete", self.detail_url()),
        ):
            with self.subTest(method=method):
                response = getattr(self.api, method)(url, {}, format="json")
                self.assertEqual(response.status_code, 405)

    def test_hidden_product_and_missing_product_both_get_404(self):
        self.offer(online_enabled=False)
        self.assertEqual(self.api.get(self.detail_url()).status_code, 404)
        self.assertEqual(self.api.get(self.detail_url(MISSING_ID)).status_code, 404)

    def test_hidden_variant_and_its_images_are_not_published(self):
        self.offer()
        hidden = make_variant(self.product, name="Hidden")
        self.offer(variant=hidden, online_enabled=False)
        self.photo("private-version", variant=hidden, is_main=True)
        general = self.photo("general")
        shown = self.photo("red", variant=self.variant)

        card = self.api.get(self.list_url).data["results"][0]
        detail = self.api.get(self.detail_url()).data
        self.assertIsNone(card["main_image"])
        self.assertIsNone(detail["main_image"])
        self.assertEqual([v["id"] for v in detail["variants"]], [self.variant.pk])
        self.assertEqual({p["id"] for p in detail["images"]}, {general.pk, shown.pk})

    def test_groups_offers_per_variant_and_counts_distinct_stores(self):
        _owner, other = make_active_store()
        blue = make_variant(self.product, name="Blue")
        self.offer()
        self.offer(store=other)
        self.offer(variant=blue)
        body = self.api.get(self.detail_url()).data
        self.assertEqual(body["store_count"], 2)
        groups = {
            v["id"]: {offer["store"]["id"] for offer in v["offers"]}
            for v in body["variants"]
        }
        self.assertEqual(
            groups,
            {self.variant.pk: {self.store.pk, other.pk}, blue.pk: {self.store.pk}},
        )

    def test_foreign_offer_returns_rial_with_store_rounding(self):
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("123456"))
        StorePricingSettings.objects.create(store=self.store, rounding_unit=100)
        self.offer(price="10", currency=currency)
        offer = self.api.get(self.detail_url()).data["variants"][0]["offers"][0]
        self.assertEqual(
            set(offer),
            {
                "store",
                "price_rial",
                "price_before_discount_rial",
                "discount_percent",
                "discount_ends_at",
            },
        )
        self.assertEqual(offer["price_rial"], "1234500")

    def test_latest_rate_below_unit_hides_product_before_pagination(self):
        currency = make_currency()
        now = timezone.now()
        make_exchange_rate(
            currency=currency, rate=Decimal("1500"), effective_from=now - timedelta(days=2)
        )
        make_exchange_rate(
            currency=currency, rate=Decimal("1"), effective_from=now - timedelta(days=1)
        )
        self.offer(price="1", currency=currency)
        listing = self.api.get(self.list_url).data
        self.assertEqual(listing["count"], 0)
        self.assertEqual(listing["results"], [])
        self.assertEqual(self.api.get(self.detail_url()).status_code, 404)

    def test_only_store_reaching_its_rounding_unit_is_counted(self):
        _owner, other = make_active_store()
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal("10"))
        StorePricingSettings.objects.create(store=other, rounding_unit=2000)
        self.offer(price="100", currency=currency)
        self.offer(store=other, price="100", currency=currency)
        card = self.api.get(self.list_url).data["results"][0]
        detail = self.api.get(self.detail_url()).data
        self.assertEqual(card["store_count"], 1)
        self.assertEqual(detail["store_count"], 1)
        offers = detail["variants"][0]["offers"]
        self.assertEqual(
            [(offer["store"]["id"], offer["price_rial"]) for offer in offers],
            [(self.store.pk, "1000")],
        )

    def test_pagination_counts_products_not_offers(self):
        self.offer()
        self.offer(variant=make_variant(self.product, name="Blue"))
        second = make_product(
            store=self.store, created_by=self.owner, status=Status.APPROVED
        )
        self.offer(variant=make_variant(second, is_default=True))
        first_page = self.api.get(self.list_url, {"page_size": 1}).data
        next_page = self.api.get(self.list_url, {"page_size": 1, "page": 2}).data
        self.assertEqual(first_page["count"], 2)
        self.assertEqual(len(first_page["results"]), 1)
        self.assertIsNotNone(first_page["next"])
        self.assertEqual(
            {first_page["results"][0]["id"], next_page["results"][0]["id"]},
            {self.product.pk, second.pk},
        )