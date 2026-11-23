from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.pricing.currencies.selectors import (
    get_currency,
    list_currencies,
    list_exchange_rates,
)
from apps.pricing.exceptions import CurrencyNotFoundError
from apps.pricing.factories import make_currency, make_exchange_rate


class ListCurrenciesTests(TestCase):
    def test_base_currency_first_then_by_code(self):
        make_currency(code="USD")
        make_currency(code="EUR")
        codes = list(list_currencies().values_list("code", flat=True))
        self.assertEqual(codes, ["IRR", "EUR", "USD"])

    def test_filters_by_is_active(self):
        make_currency(code="USD")
        make_currency(code="EUR", is_active=False)
        active = list(list_currencies(is_active=True).values_list("code", flat=True))
        inactive = list(list_currencies(is_active=False).values_list("code", flat=True))
        everything = list(list_currencies(is_active=None).values_list("code", flat=True))
        self.assertEqual(active, ["IRR", "USD"])
        self.assertEqual(inactive, ["EUR"])
        self.assertEqual(everything, ["IRR", "EUR", "USD"])


class GetCurrencyTests(TestCase):
    def test_returns_the_currency(self):
        usd = make_currency(code="USD")
        self.assertEqual(get_currency(usd.pk), usd)

    def test_missing_currency_raises_404_with_code(self):
        with self.assertRaises(CurrencyNotFoundError) as context:
            get_currency(999999)
        self.assertEqual(context.exception.status_code, 404)
        self.assertEqual(context.exception.get_codes(), "currency_not_found")


class ListExchangeRatesTests(TestCase):
    def test_newest_first_and_only_for_that_currency(self):
        now = timezone.now()
        usd = make_currency(code="USD")
        eur = make_currency(code="EUR")
        old = make_exchange_rate(currency=usd, effective_from=now - timedelta(days=3))
        new = make_exchange_rate(
            currency=usd, rate=Decimal("600000"), effective_from=now - timedelta(days=1)
        )
        make_exchange_rate(currency=eur, effective_from=now - timedelta(days=2))
        ids = [row.pk for row in list_exchange_rates(usd)]
        self.assertEqual(ids, [new.pk, old.pk])