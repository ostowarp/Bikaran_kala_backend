from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.models import TaxRate
from apps.pricing.taxes.serializers import (
    TaxClassCreateSerializer,
    TaxClassSerializer,
    TaxClassUpdateSerializer,
    TaxRateCreateSerializer,
    TaxRateSerializer,
)


class TaxClassCreateSerializerTests(TestCase):
    def test_defaults_are_filled(self):
        serializer = TaxClassCreateSerializer(data={"name": "عمومی"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["description"], "")
        self.assertIs(serializer.validated_data["is_active"], True)

    def test_requires_name(self):
        serializer = TaxClassCreateSerializer(data={})
        self.assertFalse(serializer.is_valid())
        self.assertEqual(set(serializer.errors), {"name"})

    def test_rejects_too_long_name(self):
        serializer = TaxClassCreateSerializer(data={"name": "x" * 101})
        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)


class TaxClassUpdateSerializerTests(TestCase):
    def test_empty_data_is_valid(self):
        serializer = TaxClassUpdateSerializer(data={})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {})

    def test_only_sent_fields_are_returned(self):
        serializer = TaxClassUpdateSerializer(data={"name": "جدید", "store": 5})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(dict(serializer.validated_data), {"name": "جدید"})


class TaxRateCreateSerializerTests(TestCase):
    def test_parses_percent_and_leaves_optional_fields_out(self):
        serializer = TaxRateCreateSerializer(data={"rate_percent_in_store": "10"})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        data = serializer.validated_data
        self.assertEqual(data["rate_percent_in_store"], Decimal("10"))
        self.assertNotIn("rate_percent_online", data)
        self.assertNotIn("effective_from", data)

    def test_online_null_is_allowed(self):
        serializer = TaxRateCreateSerializer(
            data={"rate_percent_in_store": "10", "rate_percent_online": None}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIsNone(serializer.validated_data["rate_percent_online"])

    def test_zero_is_valid_for_exempt_class(self):
        serializer = TaxRateCreateSerializer(
            data={"rate_percent_in_store": "0", "rate_percent_online": "0"}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["rate_percent_in_store"], Decimal("0"))

    def test_rejects_out_of_range(self):
        for value in ("-1", "100.01", "101"):
            with self.subTest(value=value):
                serializer = TaxRateCreateSerializer(
                    data={"rate_percent_in_store": value}
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("rate_percent_in_store", serializer.errors)

    def test_rejects_too_many_decimals(self):
        serializer = TaxRateCreateSerializer(data={"rate_percent_in_store": "9.999"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("rate_percent_in_store", serializer.errors)

    def test_rejects_non_number(self):
        serializer = TaxRateCreateSerializer(data={"rate_percent_in_store": "abc"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("rate_percent_in_store", serializer.errors)

    def test_requires_in_store_percent(self):
        serializer = TaxRateCreateSerializer(data={})
        self.assertFalse(serializer.is_valid())
        self.assertEqual(set(serializer.errors), {"rate_percent_in_store"})

    def test_naive_datetime_becomes_aware(self):
        serializer = TaxRateCreateSerializer(
            data={
                "rate_percent_in_store": "10",
                "effective_from": "2026-01-01T10:00:00",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertTrue(timezone.is_aware(serializer.validated_data["effective_from"]))


class OutputSerializerTests(TestCase):
    def test_tax_class_without_rates_has_null_current_rates(self):
        tax_class = make_tax_class()
        data = TaxClassSerializer(tax_class).data
        self.assertEqual(
            set(data),
            {
                "id", "name", "description", "is_active",
                "current_rate_in_store", "current_rate_online",
            },
        )
        self.assertIsNone(data["current_rate_in_store"])
        self.assertIsNone(data["current_rate_online"])

    def test_tax_class_current_rates_are_strings(self):
        tax_class = make_tax_class()
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("9"),
            rate_percent_online=Decimal("10"),
            effective_from=timezone.now() - timedelta(days=1),
        )
        data = TaxClassSerializer(tax_class).data
        self.assertEqual(data["current_rate_in_store"], "9.00")
        self.assertEqual(data["current_rate_online"], "10.00")

    def test_tax_rate_fields_and_percents_are_strings(self):
        created = make_tax_rate(
            rate_percent_in_store=Decimal("10"),
            rate_percent_online=Decimal("12.5"),
            effective_from=timezone.now() - timedelta(days=1),
        )
        saved = TaxRate.objects.get(pk=created.pk)
        data = TaxRateSerializer(saved).data
        self.assertEqual(
            set(data),
            {
                "id", "tax_class", "rate_percent_in_store", "rate_percent_online",
                "effective_from", "created_by", "created_at",
            },
        )
        self.assertEqual(data["rate_percent_in_store"], "10.00")
        self.assertEqual(data["rate_percent_online"], "12.50")