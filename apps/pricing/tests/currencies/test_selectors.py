from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.pricing.currencies.selectors import get_current_rate
from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)


class GetCurrentRateTests(TestCase):
    def test_base_currency_rate_is_one(self):
        self.assertEqual(get_current_rate(get_base_currency()), Decimal("1"))

    def test_returns_none_without_rates(self):
        self.assertIsNone(get_current_rate(make_currency()))

    def test_returns_latest_started_rate(self):
        usd = make_currency(code="USD")
        now = timezone.now()
        make_exchange_rate(
            currency=usd, rate=Decimal("580000"), effective_from=now - timedelta(days=2)
        )
        make_exchange_rate(
            currency=usd, rate=Decimal("585000"), effective_from=now - timedelta(days=1)
        )
        self.assertEqual(get_current_rate(usd), Decimal("585000"))

    def test_ignores_future_rate(self):
        usd = make_currency(code="USD")
        now = timezone.now()
        make_exchange_rate(
            currency=usd, rate=Decimal("585000"), effective_from=now - timedelta(days=1)
        )
        make_exchange_rate(
            currency=usd, rate=Decimal("590000"), effective_from=now + timedelta(days=1)
        )
        self.assertEqual(get_current_rate(usd), Decimal("585000"))

    def test_at_parameter_looks_into_past_and_future(self):
        usd = make_currency(code="USD")
        now = timezone.now()
        make_exchange_rate(
            currency=usd, rate=Decimal("580000"), effective_from=now - timedelta(days=2)
        )
        make_exchange_rate(
            currency=usd, rate=Decimal("585000"), effective_from=now - timedelta(days=1)
        )
        make_exchange_rate(
            currency=usd, rate=Decimal("590000"), effective_from=now + timedelta(days=1)
        )
        self.assertEqual(
            get_current_rate(usd, at=now - timedelta(hours=36)), Decimal("580000")
        )
        self.assertEqual(
            get_current_rate(usd, at=now + timedelta(days=2)), Decimal("590000")
        )
        self.assertIsNone(get_current_rate(usd, at=now - timedelta(days=3)))

    def test_rates_are_per_currency(self):
        usd = make_currency(code="USD")
        aed = make_currency(code="AED")
        make_exchange_rate(currency=usd, rate=Decimal("580000"))
        make_exchange_rate(currency=aed, rate=Decimal("158000"))
        self.assertEqual(get_current_rate(usd), Decimal("580000"))
        self.assertEqual(get_current_rate(aed), Decimal("158000"))