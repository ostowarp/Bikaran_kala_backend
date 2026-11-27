from datetime import timedelta

from django.utils import timezone

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import make_product, make_variant
from apps.catalog.marketplace import selectors
from apps.catalog.models import CatalogProduct, PriceKind, ProductVariant, StoreProduct
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import Currency
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import Store, StoreStatus

from .base import MISSING_ID, MarketplaceTestBase, Status, make_active_store


class VisibleOffersTests(MarketplaceTestBase):
    def assert_visible(self, item):
        self.assertIn(item.pk, self.ids(selectors.visible_offers()))

    def assert_hidden(self, item):
        self.assertNotIn(item.pk, self.ids(selectors.visible_offers()))

    def test_fully_valid_offer_is_visible(self):
        self.assert_visible(self.offer())

    def test_flag_off_is_hidden(self):
        self.assert_hidden(self.offer(online_enabled=False))

    def test_inactive_offer_is_hidden(self):
        self.assert_hidden(self.offer(is_active=False))

    def test_store_must_be_active(self):
        item = self.offer()
        for status in (StoreStatus.PENDING, StoreStatus.SUSPENDED):
            with self.subTest(status=status):
                Store.objects.filter(pk=self.store.pk).update(status=status)
                self.assert_hidden(item)

    def test_seller_must_be_active(self):
        item = self.offer()
        for status in (
            SellerStatus.INCOMPLETE,
            SellerStatus.PENDING_REVIEW,
            SellerStatus.REJECTED,
            SellerStatus.SUSPENDED,
        ):
            with self.subTest(status=status):
                Seller.objects.filter(pk=self.store.seller_id).update(status=status)
                self.assert_hidden(item)

    def test_catalog_product_must_be_approved(self):
        item = self.offer()
        for status in (Status.DRAFT, Status.PENDING, Status.REJECTED):
            with self.subTest(status=status):
                CatalogProduct.objects.filter(pk=self.product.pk).update(status=status)
                self.assert_hidden(item)

    def test_inactive_catalog_product_is_hidden(self):
        item = self.offer()
        CatalogProduct.objects.filter(pk=self.product.pk).update(is_active=False)
        self.assert_hidden(item)

    def test_inactive_variant_is_hidden(self):
        item = self.offer()
        ProductVariant.objects.filter(pk=self.variant.pk).update(is_active=False)
        self.assert_hidden(item)

    def test_missing_sale_price_is_hidden(self):
        self.assert_hidden(self.offer(price=None))

    def test_purchase_and_wholesale_prices_do_not_count(self):
        item = self.offer(price=None)
        self.set_price(item, "50000", kind=PriceKind.PURCHASE)
        self.set_price(item, "80000", kind=PriceKind.WHOLESALE)
        self.assert_hidden(item)

    def test_foreign_currency_with_rate_is_visible(self):
        currency = make_currency()
        make_exchange_rate(currency=currency)
        self.assert_visible(self.offer(price="10", currency=currency))

    def test_foreign_currency_without_rate_is_hidden(self):
        currency = make_currency()
        self.assert_hidden(self.offer(price="10", currency=currency))

    def test_future_rate_does_not_count(self):
        currency = make_currency()
        make_exchange_rate(
            currency=currency, effective_from=timezone.now() + timedelta(days=1)
        )
        self.assert_hidden(self.offer(price="10", currency=currency))

    def test_inactive_currency_is_hidden(self):
        currency = make_currency()
        make_exchange_rate(currency=currency)
        item = self.offer(price="10", currency=currency)
        Currency.objects.filter(pk=currency.pk).update(is_active=False)
        self.assert_hidden(item)


class ListMarketplaceProductsTests(MarketplaceTestBase):
    def listed(self):
        return list(selectors.list_marketplace_products())

    def test_lists_product_with_visible_offer(self):
        self.offer()
        self.assertEqual([row.pk for row in self.listed()], [self.product.pk])

    def test_product_without_offers_is_not_listed(self):
        self.assertEqual(self.listed(), [])

    def test_product_with_only_hidden_offers_is_not_listed(self):
        self.offer(online_enabled=False)
        self.assertEqual(self.listed(), [])

    def test_unapproved_product_is_not_listed(self):
        draft = make_product(
            store=self.store, created_by=self.owner, status=Status.DRAFT
        )
        self.offer(variant=make_variant(draft, is_default=True))
        self.assertEqual(self.listed(), [])

    def test_inactive_product_is_not_listed(self):
        self.offer()
        CatalogProduct.objects.filter(pk=self.product.pk).update(is_active=False)
        self.assertEqual(self.listed(), [])

    def test_product_is_listed_once_and_counts_distinct_stores(self):
        _owner, other_store = make_active_store()
        blue = make_variant(self.product, name="Blue")
        self.offer()
        self.offer(variant=blue)
        self.offer(store=other_store)
        rows = self.listed()
        self.assertEqual([row.pk for row in rows], [self.product.pk])
        self.assertEqual(rows[0].store_count, 2)

    def test_store_count_ignores_stores_that_are_not_visible(self):
        _owner, other_store = make_active_store()
        self.offer()
        self.offer(store=other_store)
        Store.objects.filter(pk=other_store.pk).update(status=StoreStatus.SUSPENDED)
        rows = self.listed()
        self.assertEqual(rows[0].store_count, 1)


class GetMarketplaceProductTests(MarketplaceTestBase):
    def test_returns_product_with_visible_offer(self):
        self.offer()
        found = selectors.get_marketplace_product(self.product.pk)
        self.assertEqual(found.pk, self.product.pk)
        self.assertEqual(found.store_count, 1)

    def test_product_without_visible_offer_is_not_found(self):
        self.offer(online_enabled=False)
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_marketplace_product(self.product.pk)

    def test_missing_id_is_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_marketplace_product(MISSING_ID)


class ListProductOffersTests(MarketplaceTestBase):
    def test_returns_only_visible_offers_of_that_product(self):
        _owner, hidden_store = make_active_store()
        other_product = make_product(
            store=self.store, created_by=self.owner, status=Status.APPROVED
        )
        other_variant = make_variant(other_product, is_default=True)
        mine = self.offer()
        self.offer(store=hidden_store)
        Store.objects.filter(pk=hidden_store.pk).update(status=StoreStatus.SUSPENDED)
        self.offer(variant=other_variant)
        found = selectors.list_product_offers(self.product)
        self.assertEqual(self.ids(found), {mine.pk})

    def test_loads_sale_price_with_currency(self):
        self.offer(price="125000")
        offer = list(selectors.list_product_offers(self.product))[0]
        self.assertEqual(len(offer.sale_prices), 1)
        self.assertEqual(int(offer.sale_prices[0].amount), 125000)
        self.assertEqual(offer.sale_prices[0].currency.code, "IRR")

    def test_does_not_load_purchase_or_wholesale_price(self):
        item = self.offer()
        self.set_price(item, "50000", kind=PriceKind.PURCHASE)
        self.set_price(item, "80000", kind=PriceKind.WHOLESALE)
        offer = list(selectors.list_product_offers(self.product))[0]
        self.assertEqual([p.kind for p in offer.sale_prices], [PriceKind.SALE])

    def test_offers_are_stored_per_variant_in_stable_order(self):
        blue = make_variant(self.product, name="Blue")
        first = self.offer()
        second = self.offer(variant=blue)
        found = list(selectors.list_product_offers(self.product))
        self.assertEqual([o.pk for o in found], [first.pk, second.pk])
        self.assertTrue(all(isinstance(o, StoreProduct) for o in found))