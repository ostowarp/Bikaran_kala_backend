from datetime import datetime, timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.pricing.currencies.selectors import get_current_rate
from apps.pricing.currencies.services import (
    create_currency,
    record_exchange_rate,
    update_currency,
)
from apps.pricing.exceptions import (
    CurrencyAlreadyExistsError,
    ExchangeRateConflictError,
    PricingValidationError,
    RateChangeTooLargeError,
)
from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)
from apps.pricing.models import Currency, ExchangeRate


class CreateCurrencyTests(TestCase):
    def setUp(self):
        self.actor = make_user()

    def _create(self, **overrides):
        values = {"code": "USD", "name": "دلار آمریکا", "symbol": "$", "decimal_places": 2}
        values.update(overrides)
        return create_currency(actor=self.actor, **values)

    def test_creates_currency_and_writes_audit(self):
        currency = self._create()
        self.assertEqual(currency.code, "USD")
        self.assertEqual(currency.name, "دلار آمریکا")
        self.assertEqual(currency.decimal_places, 2)
        self.assertFalse(currency.is_base)
        self.assertTrue(currency.is_active)
        log = AuditLog.objects.get(action="pricing.currency_created")
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.target_type, "pricing.currency")
        self.assertEqual(log.target_id, str(currency.pk))
        self.assertEqual(log.metadata["code"], "USD")

    def test_code_is_trimmed_and_uppercased(self):
        self.assertEqual(self._create(code=" usd ").code, "USD")

    def test_duplicate_code_is_rejected(self):
        self._create()
        with self.assertRaises(CurrencyAlreadyExistsError):
            self._create(code="usd")
        self.assertEqual(Currency.objects.filter(code="USD").count(), 1)

    def test_invalid_values_are_rejected(self):
        bad_inputs = [
            {"code": "U$D"},
            {"code": ""},
            {"code": "A"},
            {"code": "ABCDEFGHIJK"},
            {"name": ""},
            {"name": "x" * 101},
            {"symbol": "x" * 11},
            {"decimal_places": 9},
            {"decimal_places": -1},
            {"decimal_places": "2"},
            {"decimal_places": True},
        ]
        for overrides in bad_inputs:
            with self.subTest(overrides=overrides):
                with self.assertRaises(PricingValidationError):
                    self._create(**overrides)
        self.assertFalse(Currency.objects.filter(code="USD").exists())


class UpdateCurrencyTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.usd = make_currency(code="USD", name="dollar")

    def test_updates_fields_and_writes_audit(self):
        currency = update_currency(
            actor=self.actor,
            currency=self.usd,
            name="دلار",
            symbol="$",
            decimal_places=3,
            is_active=False,
        )
        self.assertEqual(currency.name, "دلار")
        self.assertEqual(currency.symbol, "$")
        self.assertEqual(currency.decimal_places, 3)
        self.assertFalse(currency.is_active)
        log = AuditLog.objects.get(action="pricing.currency_updated")
        self.assertEqual(log.metadata["changes"]["name"]["from"], "dollar")
        self.assertEqual(log.metadata["changes"]["name"]["to"], "دلار")
        self.assertIn("is_active", log.metadata["changes"])

    def test_unchanged_values_write_no_audit(self):
        update_currency(actor=self.actor, currency=self.usd, name="dollar")
        self.assertFalse(AuditLog.objects.filter(action="pricing.currency_updated").exists())

    def test_code_and_base_flag_cannot_be_changed(self):
        for changes in ({"code": "EUR"}, {"is_base": True}, {"unknown": 1}):
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    update_currency(actor=self.actor, currency=self.usd, **changes)
        self.usd.refresh_from_db()
        self.assertEqual(self.usd.code, "USD")
        self.assertFalse(self.usd.is_base)

    def test_base_currency_cannot_be_deactivated(self):
        irr = get_base_currency()
        with self.assertRaises(PricingValidationError):
            update_currency(actor=self.actor, currency=irr, is_active=False)
        irr.refresh_from_db()
        self.assertTrue(irr.is_active)

    def test_invalid_values_are_rejected(self):
        for changes in ({"name": ""}, {"decimal_places": 20}, {"is_active": "no"}):
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    update_currency(actor=self.actor, currency=self.usd, **changes)


class RecordExchangeRateTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.usd = make_currency(code="USD")

    def _baseline(self, rate="580000"):
        make_exchange_rate(currency=self.usd, rate=Decimal(rate))

    def _record(self, rate, **kwargs):
        return record_exchange_rate(
            actor=self.actor, currency=self.usd, rate=Decimal(rate), **kwargs
        )

    def _audit_count(self):
        return AuditLog.objects.filter(action="pricing.exchange_rate_recorded").count()

    def test_first_rate_has_no_guard(self):
        self._record("999999999")
        log = AuditLog.objects.get(action="pricing.exchange_rate_recorded")
        self.assertIsNone(log.metadata["previous_rate"])
        self.assertFalse(log.metadata["guard_overridden"])

    def test_small_change_is_accepted(self):
        self._baseline()
        rate = self._record("585000", note="به‌روزرسانی روزانه")
        self.assertEqual(rate.created_by, self.actor)
        log = AuditLog.objects.get(action="pricing.exchange_rate_recorded")
        self.assertEqual(Decimal(log.metadata["previous_rate"]), Decimal("580000"))
        self.assertEqual(Decimal(log.metadata["rate_to_irr"]), Decimal("585000"))
        self.assertEqual(log.metadata["currency"], "USD")
        self.assertFalse(log.metadata["guard_overridden"])

    def test_exactly_thirty_percent_increase_is_accepted(self):
        self._baseline()
        self._record("754000")

    def test_exactly_thirty_percent_decrease_is_accepted(self):
        self._baseline()
        self._record("406000")

    def test_increase_over_thirty_percent_is_rejected(self):
        self._baseline()
        with self.assertRaises(RateChangeTooLargeError):
            self._record("755000")
        self.assertEqual(ExchangeRate.objects.filter(currency=self.usd).count(), 1)
        self.assertEqual(self._audit_count(), 0)

    def test_decrease_over_thirty_percent_is_rejected(self):
        self._baseline()
        with self.assertRaises(RateChangeTooLargeError):
            self._record("400000")
        self.assertEqual(ExchangeRate.objects.filter(currency=self.usd).count(), 1)

    def test_confirm_allows_large_change(self):
        self._baseline()
        self._record("5800000", confirm=True)
        log = AuditLog.objects.get(action="pricing.exchange_rate_recorded")
        self.assertTrue(log.metadata["guard_overridden"])
        self.assertEqual(Decimal(log.metadata["change_percent"]), Decimal("900.00"))

    def test_confirm_must_be_real_true(self):
        self._baseline()
        for value in ("true", 1, "yes"):
            with self.subTest(confirm=value):
                with self.assertRaises(RateChangeTooLargeError):
                    self._record("755000", confirm=value)

    def test_scheduled_rate_is_baseline_for_later_rate(self):
        self._baseline()
        now = timezone.now()
        self._record("750000", effective_from=now + timedelta(days=1))
        # نسبت به نرخ جاری (580,000) بیش از ۳۰٪ است ولی نسبت به نرخ برنامه‌ریزی‌شدهٔ قبلی (750,000) نه
        self._record("950000", effective_from=now + timedelta(days=2))
        self.assertEqual(
            get_current_rate(self.usd, at=now + timedelta(days=3)), Decimal("950000")
        )

    def test_base_currency_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            record_exchange_rate(
                actor=self.actor, currency=get_base_currency(), rate=Decimal("1")
            )

    def test_invalid_rates_are_rejected(self):
        bad_rates = ["abc", "NaN", "Infinity", 0, -1, "1.23456", Decimal(10) ** 14]
        for value in bad_rates:
            with self.subTest(rate=value):
                with self.assertRaises(PricingValidationError):
                    record_exchange_rate(
                        actor=self.actor, currency=self.usd, rate=value
                    )
        self.assertFalse(ExchangeRate.objects.filter(currency=self.usd).exists())

    def test_same_time_is_rejected(self):
        moment = timezone.now() - timedelta(hours=1)
        make_exchange_rate(currency=self.usd, effective_from=moment)
        with self.assertRaises(ExchangeRateConflictError):
            self._record("585000", effective_from=moment)

    def test_naive_time_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self._record("585000", effective_from=datetime(2030, 1, 1))

    def test_default_time_makes_rate_current(self):
        self._record("585000")
        self.assertEqual(get_current_rate(self.usd), Decimal("585000"))

    def test_note_is_saved_and_limited(self):
        rate = self._record("585000", note="  یادداشت  ")
        self.assertEqual(rate.note, "یادداشت")
        with self.assertRaises(PricingValidationError):
            self._record("586000", note="x" * 256)

    def test_inactive_currency_can_receive_rate(self):
        gbp = make_currency(code="GBP", is_active=False)
        record_exchange_rate(actor=self.actor, currency=gbp, rate=Decimal("700000"))
        self.assertEqual(get_current_rate(gbp), Decimal("700000"))