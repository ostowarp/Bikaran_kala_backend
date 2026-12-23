"""Test of the price time of the online checkout preview."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.invoices.online import services
from apps.invoices.tests.test_online_preview import PreviewBase
from apps.pricing.factories import make_currency, make_exchange_rate


class PreviewTimeTests(PreviewBase):
    def test_price_uses_the_rate_of_the_given_time(self):
        now = timezone.now()
        currency = make_currency()
        for rate, days in (("1000", 3), ("2000", 1)):
            make_exchange_rate(
                currency,
                rate=Decimal(rate),
                effective_from=now - timedelta(days=days),
            )
        variant = self.offer(price=None)
        self.set_price(variant, "100", currency=currency)
        self.put(variant, 5)
        for days, price in ((2, 100000), (0, 200000)):
            with self.subTest(days=days):
                lines, _totals = services.preview_checkout(
                    buyer=self.buyer,
                    receiver=dict(self.receiver),
                    rows=[self.item_row(variant)],
                    at=now - timedelta(days=days),
                )
                self.assertEqual(lines[0].unit_price, price)