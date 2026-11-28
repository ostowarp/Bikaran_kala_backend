from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.catalog.marketplace import pricing, selectors
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import ExchangeRate, StorePricingSettings

from .base import MarketplaceTestBase, make_active_store


class RoundingUnitsTests(MarketplaceTestBase):
    def test_default_when_store_has_no_settings(self):
        result = pricing.rounding_units([self.store.pk])
        self.assertEqual(result, {self.store.pk: 1000})

    def test_uses_saved_unit(self):
        StorePricingSettings.objects.create(store=self.store, rounding_unit=500)
        result = pricing.rounding_units([self.store.pk])
        self.assertEqual(result, {self.store.pk: 500})

    def test_returns_only_requested_stores(self):
        _owner, other = make_active_store()
        StorePricingSettings.objects.create(store=other, rounding_unit=10)
        result = pricing.rounding_units([self.store.pk])
        self.assertEqual(result, {self.store.pk: 1000})

    def test_empty_input_gives_empty_result(self):
        self.assertEqual(pricing.rounding_units([]), {})


class SalePriceRialTests(MarketplaceTestBase):
    def load(self):
        return list(selectors.list_product_offers(self.product))[0]

    def price_of(self, offer):
        units = pricing.rounding_units([offer.store_id])
        return pricing.sale_price_rial(offer, units)

    def foreign_offer(self, amount="10", rate="123456"):
        currency = make_currency()
        make_exchange_rate(currency=currency, rate=Decimal(rate))
        self.offer(price=amount, currency=currency)
        return self.load()

    def test_base_currency_is_returned_without_rounding(self):
        self.offer(price="123456")
        self.assertEqual(self.price_of(self.load()), Decimal("123456"))

    def test_foreign_currency_is_converted_and_rounded_down(self):
        offer = self.foreign_offer()
        self.assertEqual(self.price_of(offer), Decimal("1234000"))

    def test_uses_rounding_unit_of_the_store(self):
        StorePricingSettings.objects.create(store=self.store, rounding_unit=100)
        offer = self.foreign_offer()
        self.assertEqual(self.price_of(offer), Decimal("1234500"))

    def test_amount_below_rounding_unit_gives_none(self):
        offer = self.foreign_offer(amount="1", rate="1000")
        StorePricingSettings.objects.create(store=self.store, rounding_unit=2000)
        self.assertIsNone(self.price_of(offer))

    def test_missing_rate_gives_none(self):
        offer = self.foreign_offer()
        ExchangeRate.objects.update(effective_from=timezone.now() + timedelta(days=1))
        self.assertIsNone(self.price_of(offer))

    def test_inactive_currency_gives_none(self):
        offer = self.foreign_offer()
        offer.sale_prices[0].currency.is_active = False
        self.assertIsNone(self.price_of(offer))

    def test_offer_without_sale_price_gives_none(self):
        self.offer()
        offer = self.load()
        offer.sale_prices = []
        self.assertIsNone(self.price_of(offer))


class FormatRialTests(MarketplaceTestBase):
    def test_trailing_zeros_are_removed(self):
        self.assertEqual(pricing.format_rial(Decimal("100000.0000")), "100000")

    def test_fraction_is_kept(self):
        self.assertEqual(pricing.format_rial(Decimal("1500.50")), "1500.5")

    def test_no_scientific_notation(self):
        self.assertEqual(pricing.format_rial(Decimal("1E+3")), "1000")
        self.assertEqual(pricing.format_rial(Decimal("5E+6")), "5000000")