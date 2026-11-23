from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)
from apps.pricing.models import ExchangeRate


class CurrencyModelTests(TestCase):
    def test_irr_is_seeded_as_base(self):
        irr = get_base_currency()
        self.assertTrue(irr.is_base)
        self.assertTrue(irr.is_active)
        self.assertEqual(irr.decimal_places, 0)

    def test_only_one_base_currency_allowed(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_currency(is_base=True)

    def test_many_non_base_currencies_allowed(self):
        make_currency()
        make_currency()

    def test_code_is_unique(self):
        make_currency(code="USD")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_currency(code="USD")


class ExchangeRateModelTests(TestCase):
    def test_same_currency_and_time_rejected(self):
        usd = make_currency(code="USD")
        moment = timezone.now() - timedelta(hours=1)
        make_exchange_rate(currency=usd, effective_from=moment)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_exchange_rate(currency=usd, effective_from=moment)

    def test_same_time_for_other_currency_allowed(self):
        moment = timezone.now() - timedelta(hours=1)
        make_exchange_rate(currency=make_currency(), effective_from=moment)
        make_exchange_rate(currency=make_currency(), effective_from=moment)

    def test_rate_must_be_positive(self):
        usd = make_currency(code="USD")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_exchange_rate(currency=usd, rate=Decimal("0"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_exchange_rate(currency=usd, rate=Decimal("-5"))

    def test_history_is_ordered_newest_first(self):
        usd = make_currency(code="USD")
        now = timezone.now()
        old = make_exchange_rate(currency=usd, effective_from=now - timedelta(hours=2))
        new = make_exchange_rate(currency=usd, effective_from=now - timedelta(hours=1))
        self.assertEqual(list(ExchangeRate.objects.filter(currency=usd)), [new, old])

    def test_currency_with_rates_cannot_be_deleted(self):
        usd = make_currency(code="USD")
        make_exchange_rate(currency=usd)
        with self.assertRaises(ProtectedError):
            usd.delete()