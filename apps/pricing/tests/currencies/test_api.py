from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.factories import client_for, items, make_staff
from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)
from apps.pricing.models import Currency, ExchangeRate

CURRENCY_VIEW = "platform.pricing.currency.view"
CURRENCY_MANAGE = "platform.pricing.currency.manage"
RATE_VIEW = "platform.pricing.exchange_rate.view"
RATE_MANAGE = "platform.pricing.exchange_rate.manage"


def error_code(response):
    return response.data["error"]["code"]


class CurrencyApiTests(TestCase):
    def setUp(self):
        self.reader = client_for(make_staff([CURRENCY_VIEW]))
        self.writer = client_for(make_staff([CURRENCY_VIEW, CURRENCY_MANAGE]))
        self.list_url = reverse("pricing-currency-list")

    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url)
        self.assertIn(response.status_code, (401, 403))

    def test_list_requires_view_permission(self):
        nobody = client_for(make_staff([]))
        self.assertEqual(nobody.get(self.list_url).status_code, 403)

    def test_list_returns_base_first_then_by_code(self):
        make_currency(code="USD")
        make_currency(code="EUR")
        response = self.reader.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        codes = [row["code"] for row in items(response)]
        self.assertEqual(codes, ["IRR", "EUR", "USD"])

    def test_list_filters_by_is_active(self):
        make_currency(code="USD")
        make_currency(code="EUR", is_active=False)
        response = self.reader.get(self.list_url + "?is_active=false")
        codes = [row["code"] for row in items(response)]
        self.assertEqual(codes, ["EUR"])

    def test_list_invalid_is_active_returns_400(self):
        response = self.reader.get(self.list_url + "?is_active=maybe")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")

    def test_create_requires_manage_permission(self):
        response = self.reader.post(
            self.list_url, {"code": "USD", "name": "Dollar"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Currency.objects.filter(code="USD").exists())

    def test_create_returns_201_and_uppercases_code(self):
        response = self.writer.post(
            self.list_url, {"code": "usd", "name": "Dollar"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["code"], "USD")
        self.assertIs(response.data["is_base"], False)
        self.assertEqual(response.data["decimal_places"], 2)
        self.assertTrue(Currency.objects.filter(code="USD").exists())

    def test_create_duplicate_returns_400(self):
        make_currency(code="USD")
        response = self.writer.post(
            self.list_url, {"code": "usd", "name": "Dollar 2"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "currency_code_exists")

    def test_create_without_required_fields_returns_validation_error(self):
        response = self.writer.post(self.list_url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")
        self.assertIn("code", response.data["error"]["details"])

    def test_detail_returns_currency(self):
        usd = make_currency(code="USD")
        response = self.reader.get(reverse("pricing-currency-detail", args=[usd.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["code"], "USD")

    def test_detail_missing_returns_404(self):
        response = self.reader.get(reverse("pricing-currency-detail", args=[999999]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "currency_not_found")

    def test_patch_updates_currency(self):
        usd = make_currency(code="USD")
        url = reverse("pricing-currency-detail", args=[usd.pk])
        response = self.writer.patch(
            url, {"name": "US Dollar", "is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "US Dollar")
        usd.refresh_from_db()
        self.assertEqual(usd.name, "US Dollar")
        self.assertFalse(usd.is_active)

    def test_patch_requires_manage_permission(self):
        usd = make_currency(code="USD")
        url = reverse("pricing-currency-detail", args=[usd.pk])
        response = self.reader.patch(url, {"name": "Changed"}, format="json")
        self.assertEqual(response.status_code, 403)
        usd.refresh_from_db()
        self.assertNotEqual(usd.name, "Changed")

    def test_patch_rejects_code_and_is_base(self):
        usd = make_currency(code="USD")
        url = reverse("pricing-currency-detail", args=[usd.pk])
        for payload in ({"code": "XXX"}, {"is_base": True}):
            with self.subTest(payload=payload):
                response = self.writer.patch(url, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(error_code(response), "pricing_validation_error")
        usd.refresh_from_db()
        self.assertEqual(usd.code, "USD")
        self.assertFalse(usd.is_base)

    def test_patch_cannot_deactivate_base_currency(self):
        irr = get_base_currency()
        url = reverse("pricing-currency-detail", args=[irr.pk])
        response = self.writer.patch(url, {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")
        irr.refresh_from_db()
        self.assertTrue(irr.is_active)

    def test_delete_is_not_allowed(self):
        usd = make_currency(code="USD")
        url = reverse("pricing-currency-detail", args=[usd.pk])
        self.assertEqual(self.writer.delete(url).status_code, 405)
        self.assertTrue(Currency.objects.filter(pk=usd.pk).exists())


class ExchangeRateApiTests(TestCase):
    def setUp(self):
        self.reader_user = make_staff([RATE_VIEW])
        self.writer_user = make_staff([RATE_VIEW, RATE_MANAGE])
        self.reader = client_for(self.reader_user)
        self.writer = client_for(self.writer_user)
        self.usd = make_currency(code="USD")
        self.url = reverse("pricing-currency-rate-list", args=[self.usd.pk])

    def _seed_rate(self, rate="580000", days_ago=1):
        return make_exchange_rate(
            currency=self.usd,
            rate=Decimal(rate),
            effective_from=timezone.now() - timedelta(days=days_ago),
        )

    def test_list_requires_exchange_rate_view_permission(self):
        only_currency = client_for(make_staff([CURRENCY_VIEW]))
        self.assertEqual(only_currency.get(self.url).status_code, 403)

    def test_list_is_newest_first(self):
        old = self._seed_rate("580000", days_ago=3)
        new = self._seed_rate("600000", days_ago=1)
        response = self.reader.get(self.url)
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [new.pk, old.pk])

    def test_list_for_missing_currency_returns_404(self):
        url = reverse("pricing-currency-rate-list", args=[999999])
        response = self.reader.get(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "currency_not_found")

    def test_create_requires_manage_permission(self):
        response = self.reader.post(self.url, {"rate": "580000"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ExchangeRate.objects.count(), 0)

    def test_create_returns_201(self):
        response = self.writer.post(
            self.url, {"rate": "580000", "note": "first"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["rate_to_irr"], "580000.0000")
        self.assertEqual(response.data["created_by"], self.writer_user.pk)
        self.assertEqual(response.data["currency"], self.usd.pk)
        self.assertEqual(ExchangeRate.objects.filter(currency=self.usd).count(), 1)

    def test_create_large_change_without_confirm_is_rejected(self):
        self._seed_rate("580000")
        response = self.writer.post(self.url, {"rate": "900000"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "rate_change_too_large")
        self.assertEqual(ExchangeRate.objects.filter(currency=self.usd).count(), 1)

    def test_create_large_change_with_confirm_true(self):
        self._seed_rate("580000")
        response = self.writer.post(
            self.url, {"rate": "900000", "confirm": True}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ExchangeRate.objects.filter(currency=self.usd).count(), 2)

    def test_create_large_change_with_string_confirm(self):
        self._seed_rate("580000")
        response = self.writer.post(
            self.url, {"rate": "900000", "confirm": "true"}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_create_for_base_currency_returns_400(self):
        irr = get_base_currency()
        url = reverse("pricing-currency-rate-list", args=[irr.pk])
        response = self.writer.post(url, {"rate": "1"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")

    def test_create_with_invalid_rate_returns_validation_error(self):
        for value in ("abc", "1.23456", ""):
            with self.subTest(value=value):
                response = self.writer.post(self.url, {"rate": value}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(error_code(response), "validation_error")
        self.assertEqual(ExchangeRate.objects.count(), 0)

    def test_rates_cannot_be_modified(self):
        for method in (self.writer.put, self.writer.patch, self.writer.delete):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(self.url).status_code, 405)