from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.pricing.currencies.serializers import (
    CurrencyCreateSerializer,
    CurrencySerializer,
    CurrencyUpdateSerializer,
    ExchangeRateCreateSerializer,
    ExchangeRateSerializer,
)
from apps.pricing.factories import make_currency, make_exchange_rate
from apps.pricing.models import ExchangeRate


class CurrencyCreateSerializerTests(TestCase):
    def test_defaults_are_filled(self):
        serializer = CurrencyCreateSerializer(data={"code": "USD", "name": "Dollar"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["symbol"], "")
        self.assertEqual(serializer.validated_data["decimal_places"], 2)
        self.assertIs(serializer.validated_data["is_active"], True)

    def test_requires_code_and_name(self):
        serializer = CurrencyCreateSerializer(data={})
        self.assertFalse(serializer.is_valid())
        self.assertEqual(set(serializer.errors), {"code", "name"})

    def test_rejects_bad_decimal_places(self):
        for value in (9, -1, "abc"):
            with self.subTest(value=value):
                serializer = CurrencyCreateSerializer(
                    data={"code": "USD", "name": "Dollar", "decimal_places": value}
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("decimal_places", serializer.errors)

    def test_accepts_string_boolean(self):
        serializer = CurrencyCreateSerializer(
            data={"code": "USD", "name": "Dollar", "is_active": "false"}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIs(serializer.validated_data["is_active"], False)


class CurrencyUpdateSerializerTests(TestCase):
    def test_empty_data_is_valid(self):
        serializer = CurrencyUpdateSerializer(data={})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {})

    def test_only_sent_fields_are_returned(self):
        serializer = CurrencyUpdateSerializer(data={"name": "New", "code": "XXX"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(dict(serializer.validated_data), {"name": "New"})


class ExchangeRateCreateSerializerTests(TestCase):
    def test_parses_rate_and_fills_defaults(self):
        serializer = ExchangeRateCreateSerializer(data={"rate": "580000"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        data = serializer.validated_data
        self.assertEqual(data["rate"], Decimal("580000"))
        self.assertEqual(data["note"], "")
        self.assertIs(data["confirm"], False)
        self.assertNotIn("effective_from", data)

    def test_rejects_too_many_decimals(self):
        serializer = ExchangeRateCreateSerializer(data={"rate": "1.23456"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("rate", serializer.errors)

    def test_rejects_non_number(self):
        serializer = ExchangeRateCreateSerializer(data={"rate": "abc"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("rate", serializer.errors)

    def test_confirm_accepts_string_true(self):
        serializer = ExchangeRateCreateSerializer(
            data={"rate": "580000", "confirm": "true"}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIs(serializer.validated_data["confirm"], True)

    def test_naive_datetime_becomes_aware(self):
        serializer = ExchangeRateCreateSerializer(
            data={"rate": "580000", "effective_from": "2026-01-01T10:00:00"}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertTrue(timezone.is_aware(serializer.validated_data["effective_from"]))


class OutputSerializerTests(TestCase):
    def test_currency_fields(self):
        usd = make_currency(code="USD")
        data = CurrencySerializer(usd).data
        self.assertEqual(
            set(data),
            {"id", "code", "name", "symbol", "decimal_places", "is_base", "is_active"},
        )
        self.assertEqual(data["code"], "USD")

    def test_exchange_rate_fields_and_rate_is_string(self):
        usd = make_currency(code="USD")
        created = make_exchange_rate(currency=usd, rate=Decimal("580000"))
        saved = ExchangeRate.objects.get(pk=created.pk)
        data = ExchangeRateSerializer(saved).data
        self.assertEqual(
            set(data),
            {
                "id", "currency", "rate_to_irr", "effective_from",
                "created_by", "note", "created_at",
            },
        )
        self.assertEqual(data["rate_to_irr"], "580000.0000")