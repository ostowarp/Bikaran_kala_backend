"""Tests of the discount upper bound in the sale invoice create API."""
from decimal import Decimal

from apps.inventory.tests.stock.api_base import details
from apps.invoices.tests.sale_api_base import SaleApiBase

ROW_TOTAL = 200000


class DiscountLimitTests(SaleApiBase):
    def sell_with(self, value, user=None):
        line = self.api_line(discount_amount=value)
        body = self.payload([line])
        return self.create(user or self.discounter, body)

    def test_one_rial_above_the_row_gets_400(self):
        response = self.sell_with(ROW_TOTAL + 1)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("lines", details(response))
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))

    def test_discount_equal_to_the_row_is_sold_free(self):
        response = self.sell_with(ROW_TOTAL)
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertEqual(data["discount_total"], ROW_TOTAL)
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["lines"][0]["line_total"], 0)
        self.assertEqual(self.stock_of(self.variant), Decimal("98"))

    def test_excess_without_permission_gets_403(self):
        response = self.sell_with(ROW_TOTAL + 1, self.seller)
        self.assertEqual(response.status_code, 403, response.data)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))