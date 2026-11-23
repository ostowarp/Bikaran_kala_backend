from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.pricing.currencies.conversion import convert_to_irr
from apps.pricing.exceptions import (
    CurrencyInactiveError,
    ExchangeRateNotFoundError,
    PricingValidationError,
)
from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)


class ConvertToIrrTests(TestCase):
    def setUp(self):
        self.usd = make_currency(code="USD")
        make_exchange_rate(currency=self.usd, rate=Decimal("580000"))

    def test_base_currency_is_returned_unchanged(self):
        result = convert_to_irr(Decimal("1234567"), get_base_currency())
        self.assertEqual(result, Decimal("1234567"))

    def test_converts_and_rounds_down_to_thousand(self):
        # 12.34 × 580,000 = 7,157,200
        self.assertEqual(convert_to_irr(Decimal("12.34"), self.usd), Decimal("7157000"))

    def test_rounds_down_not_to_nearest(self):
        # 12.3459 × 580,000 = 7,160,622 (نزدیک‌ترین ۷,۱۶۱,۰۰۰ می‌شد)
        self.assertEqual(
            convert_to_irr(Decimal("12.3459"), self.usd), Decimal("7160000")
        )

    def test_exact_multiple_is_unchanged(self):
        self.assertEqual(convert_to_irr(Decimal("10"), self.usd), Decimal("5800000"))

    def test_custom_rounding_unit(self):
        result = convert_to_irr(Decimal("12.34"), self.usd, rounding_unit=100)
        self.assertEqual(result, Decimal("7157200"))

    def test_string_amount_is_accepted(self):
        self.assertEqual(convert_to_irr("12.34", self.usd), Decimal("7157000"))

    def test_uses_rate_at_given_time(self):
        now = timezone.now()
        eur = make_currency(code="EUR")
        make_exchange_rate(
            currency=eur, rate=Decimal("600000"), effective_from=now - timedelta(days=2)
        )
        make_exchange_rate(
            currency=eur, rate=Decimal("650000"), effective_from=now - timedelta(days=1)
        )
        self.assertEqual(convert_to_irr(Decimal("1"), eur), Decimal("650000"))
        self.assertEqual(
            convert_to_irr(Decimal("1"), eur, at=now - timedelta(hours=36)),
            Decimal("600000"),
        )

    def test_future_only_rate_is_not_found(self):
        aed = make_currency(code="AED")
        make_exchange_rate(
            currency=aed,
            rate=Decimal("158000"),
            effective_from=timezone.now() + timedelta(days=1),
        )
        with self.assertRaises(ExchangeRateNotFoundError):
            convert_to_irr(Decimal("1"), aed)

    def test_currency_without_rate_is_not_found(self):
        with self.assertRaises(ExchangeRateNotFoundError):
            convert_to_irr(Decimal("1"), make_currency())

    def test_inactive_currency_is_rejected(self):
        gbp = make_currency(code="GBP", is_active=False)
        make_exchange_rate(currency=gbp, rate=Decimal("700000"))
        with self.assertRaises(CurrencyInactiveError):
            convert_to_irr(Decimal("1"), gbp)

    def test_non_positive_amount_is_rejected(self):
        for value in (Decimal("0"), Decimal("-1")):
            with self.assertRaises(PricingValidationError):
                convert_to_irr(value, self.usd)

    def test_invalid_amount_is_rejected(self):
        for value in ("abc", "NaN", "Infinity"):
            with self.assertRaises(PricingValidationError):
                convert_to_irr(value, self.usd)

    def test_result_below_rounding_unit_is_rejected(self):
        # 0.0001 × 580,000 = 58 ریال که با گرد کردن ۰ می‌شود
        with self.assertRaises(PricingValidationError):
            convert_to_irr(Decimal("0.0001"), self.usd)

    def test_invalid_rounding_unit_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            convert_to_irr(Decimal("1"), self.usd, rounding_unit=0)