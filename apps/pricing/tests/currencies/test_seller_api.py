from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import client_for, items
from apps.pricing.factories import make_currency, make_exchange_rate


class StoreCurrencyListApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse(
            "pricing-store-currency-list",
            kwargs={"store_id": self.store.pk},
        )

    def _list(self, user=None):
        response = client_for(user or self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        return items(response)

    def _rows_by_code(self, user=None):
        return {row["code"]: row for row in self._list(user)}

    def test_lists_base_currency_with_rate_one(self):
        row = self._rows_by_code()["IRR"]
        self.assertTrue(row["is_base"])
        self.assertEqual(row["current_rate"], "1")

    def test_currency_with_rate_shows_current_rate_as_string(self):
        usd = make_currency(code="USD")
        make_exchange_rate(currency=usd, rate=Decimal("580000"))
        value = self._rows_by_code()["USD"]["current_rate"]
        self.assertIsInstance(value, str)
        self.assertEqual(Decimal(value), Decimal("580000"))

    def test_currency_without_rate_has_null_rate(self):
        make_currency(code="EUR")
        self.assertIsNone(self._rows_by_code()["EUR"]["current_rate"])

    def test_future_rate_is_not_current(self):
        usd = make_currency(code="USD")
        make_exchange_rate(
            currency=usd,
            rate=Decimal("700000"),
            effective_from=timezone.now() + timedelta(days=1),
        )
        self.assertIsNone(self._rows_by_code()["USD"]["current_rate"])

    def test_latest_effective_rate_wins(self):
        usd = make_currency(code="USD")
        now = timezone.now()
        make_exchange_rate(
            currency=usd,
            rate=Decimal("500000"),
            effective_from=now - timedelta(days=10),
        )
        make_exchange_rate(
            currency=usd,
            rate=Decimal("600000"),
            effective_from=now - timedelta(days=1),
        )
        value = self._rows_by_code()["USD"]["current_rate"]
        self.assertEqual(Decimal(value), Decimal("600000"))

    def test_inactive_currency_is_hidden(self):
        make_currency(code="OLD", is_active=False)
        self.assertNotIn("OLD", self._rows_by_code())

    def test_base_currency_comes_first(self):
        make_currency(code="AAA")
        codes = [row["code"] for row in self._list()]
        self.assertEqual(codes[0], "IRR")

    def test_item_has_exactly_expected_fields(self):
        row = self._rows_by_code()["IRR"]
        self.assertEqual(
            set(row),
            {
                "id",
                "code",
                "name",
                "symbol",
                "decimal_places",
                "is_base",
                "current_rate",
            },
        )

    def test_stranger_gets_404(self):
        stranger = make_user()
        response = client_for(stranger).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = client_for(member).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_member_with_product_view_gets_200(self):
        member, _ = add_member(self.store, {"products.product.view"})
        response = client_for(member).get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_write_methods_are_not_allowed(self):
        response = client_for(self.owner).post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 405)