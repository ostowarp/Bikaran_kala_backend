"""More tests of the sale prices, added after the mutation run."""
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.invoices.sales import services
from apps.invoices.tests.sale_price_base import SalePriceBase

ROW_WORD = "\u0631\u062f\u06cc\u0641"


class PriceLinesMoreTests(SalePriceBase):
    def price(self, *rows):
        return services.price_lines(self.store, list(rows))

    def test_two_prices_in_the_base_currency(self):
        first = self.make_item()
        self.set_price(first, "1000")
        second = self.make_item()
        self.set_price(second, "2000")
        rows = self.price(self.row(first), self.row(second))
        self.assertEqual([row["unit_price"] for row in rows], [1000, 2000])

    def test_two_prices_in_one_foreign_currency(self):
        currency = self.foreign("600123")
        first = self.make_item()
        self.set_price(first, "12.5", currency=currency)
        second = self.make_item()
        self.set_price(second, "20", currency=currency)
        rows = self.price(self.row(first), self.row(second))
        prices = [row["unit_price"] for row in rows]
        self.assertEqual(prices, [7501000, 12002000])

    def test_shapeless_row_between_priced_rows(self):
        variant = self.make_item()
        self.set_price(variant, "15000")
        shapeless = {"quantity": "1"}
        rows = self.price(self.row(variant), shapeless, "text")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["unit_price"], 15000)
        self.assertIs(rows[1], shapeless)
        self.assertEqual(rows[2], "text")

    def test_each_cause_has_its_own_message(self):
        no_price = self.make_item()
        inactive = self.make_item(is_active=False)
        self.set_price(inactive, "1000")
        other_owner, other_store = make_store()
        foreign_item = self.make_item(store=other_store, owner=other_owner)
        self.set_price(foreign_item, "1000", store=other_store)
        rows = [
            self.row(no_price),
            self.row(inactive),
            self.row(foreign_item),
        ]
        with self.assertRaises(ValidationError) as ctx:
            services.price_lines(self.store, rows)
        messages = [str(text) for text in ctx.exception.detail["lines"]]
        self.assertEqual(
            messages,
            [
                f"{ROW_WORD} 1: {services._NO_PRICE}",
                f"{ROW_WORD} 2: {services._INACTIVE}",
                f"{ROW_WORD} 3: {services._NOT_DEFINED}",
            ],
        )


class MessagesTests(SimpleTestCase):
    def test_messages_of_a_dict(self):
        detail = {"a": ["one", "two"], "b": ["three"]}
        self.assertEqual(services._messages(detail), "one two three")

    def test_messages_of_a_list(self):
        self.assertEqual(services._messages(["one", "two"]), "one two")