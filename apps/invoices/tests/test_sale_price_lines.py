"""Tests of price_lines: the server prices of the sale lines."""
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.catalog.models import PriceKind
from apps.invoices.sales import selectors, services
from apps.invoices.tests.sale_price_base import SalePriceBase
from apps.pricing.factories import make_currency
from apps.pricing.models import StorePricingSettings

ROW_WORD = "\u0631\u062f\u06cc\u0641"


class PriceLinesTests(SalePriceBase):
    def price(self, *rows):
        return services.price_lines(self.store, list(rows))

    def rejected(self, rows, numbers):
        """price_lines must reject; check the row numbers of the errors."""
        with self.assertRaises(ValidationError) as ctx:
            services.price_lines(self.store, rows)
        messages = ctx.exception.detail["lines"]
        self.assertEqual(len(messages), len(numbers))
        for message, number in zip(messages, numbers):
            self.assertTrue(
                str(message).startswith(f"{ROW_WORD} {number}:"), message
            )

    def test_base_currency_whole_rial(self):
        variant = self.make_item()
        self.set_price(variant, "15000")
        source = self.row(variant, "2", discount_amount=500)
        rows = self.price(source)
        self.assertEqual(rows[0]["unit_price"], 15000)
        self.assertIsInstance(rows[0]["unit_price"], int)
        self.assertEqual(rows[0]["quantity"], "2")
        self.assertEqual(rows[0]["discount_amount"], 500)
        self.assertIs(rows[0]["variant"], variant)
        self.assertNotIn("unit_price", source)

    def test_base_currency_fraction_rejected(self):
        variant = self.make_item()
        self.set_price(variant, "15000.5")
        self.rejected([self.row(variant)], [1])

    def test_foreign_currency_converted_and_rounded_down(self):
        variant = self.make_item()
        self.set_price(variant, "12.5", currency=self.foreign("600123"))
        rows = self.price(self.row(variant))
        # 12.5 * 600123 = 7501537.5 -> down to a multiple of 1000
        self.assertEqual(rows[0]["unit_price"], 7501000)

    def test_rounding_unit_of_the_store(self):
        StorePricingSettings.objects.create(
            store=self.store, rounding_unit=100
        )
        variant = self.make_item()
        self.set_price(variant, "12.5", currency=self.foreign("600123"))
        rows = self.price(self.row(variant))
        self.assertEqual(rows[0]["unit_price"], 7501500)

    def test_default_rounding_unit_without_settings(self):
        self.assertEqual(selectors.store_rounding_unit(self.store), 1000)
        StorePricingSettings.objects.create(
            store=self.store, rounding_unit=500
        )
        self.assertEqual(selectors.store_rounding_unit(self.store), 500)

    def test_only_sale_price_is_used(self):
        variant = self.make_item()
        self.set_price(variant, "1000", kind=PriceKind.PURCHASE)
        self.set_price(variant, "2000", kind=PriceKind.WHOLESALE)
        self.set_price(variant, "3000", kind=PriceKind.SALE)
        rows = self.price(self.row(variant))
        self.assertEqual(rows[0]["unit_price"], 3000)

    def test_missing_sale_price_rejected(self):
        variant = self.make_item()
        self.set_price(variant, "1000", kind=PriceKind.PURCHASE)
        self.rejected([self.row(variant)], [1])

    def test_missing_rate_rejected(self):
        variant = self.make_item()
        self.set_price(variant, "12.5", currency=make_currency())
        self.rejected([self.row(variant)], [1])

    def test_inactive_currency_rejected(self):
        variant = self.make_item()
        currency = self.foreign(is_active=False)
        self.set_price(variant, "12.5", currency=currency)
        self.rejected([self.row(variant)], [1])

    def test_variant_not_sold_by_store_rejected(self):
        other_owner, other_store = make_store()
        variant = self.make_item(store=other_store, owner=other_owner)
        self.set_price(variant, "1000", store=other_store)
        self.rejected([self.row(variant)], [1])

    def test_inactive_store_product_rejected(self):
        variant = self.make_item(is_active=False)
        self.set_price(variant, "1000")
        self.rejected([self.row(variant)], [1])

    def test_every_bad_row_reported(self):
        good = self.make_item()
        self.set_price(good, "1000")
        no_price = self.make_item()
        inactive = self.make_item(is_active=False)
        self.set_price(inactive, "1000")
        rows = [
            self.row(good),
            self.row(no_price),
            self.row(inactive),
        ]
        self.rejected(rows, [2, 3])

    def test_same_variant_in_two_rows(self):
        variant = self.make_item()
        self.set_price(variant, "12.5", currency=self.foreign("600123"))
        rows = self.price(
            self.row(variant, "1"), self.row(variant, "5")
        )
        self.assertEqual(rows[0]["unit_price"], 7501000)
        self.assertEqual(rows[1]["unit_price"], 7501000)
        self.assertEqual(rows[1]["quantity"], "5")

    def test_client_unit_price_is_overwritten(self):
        variant = self.make_item()
        self.set_price(variant, "15000")
        rows = self.price(self.row(variant, unit_price=1))
        self.assertEqual(rows[0]["unit_price"], 15000)

    def test_unpriceable_rows_pass_through(self):
        shapeless = {"quantity": "1"}
        rows = services.price_lines(self.store, [shapeless, "text"])
        self.assertIs(rows[0], shapeless)
        self.assertEqual(rows[1], "text")

    def test_base_prices_are_read_in_three_queries(self):
        variant = self.make_item()
        self.set_price(variant, "15000")
        rows = [self.row(variant), self.row(variant)]
        with self.assertNumQueries(3):
            self.price(*rows)

    def test_same_foreign_price_asks_the_rate_once(self):
        variant = self.make_item()
        self.set_price(variant, "12.5", currency=self.foreign("600123"))
        rows = [self.row(variant), self.row(variant)]
        with self.assertNumQueries(4):
            self.price(*rows)