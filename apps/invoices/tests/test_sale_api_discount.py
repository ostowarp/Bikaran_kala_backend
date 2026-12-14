"""Tests of the discount rules of the sale invoice create API."""
from decimal import Decimal

from apps.access.factories import add_member
from apps.core.models import AuditLog
from apps.inventory.tests.stock.api_base import details
from apps.invoices.tests.sale_api_base import DISCOUNT, SaleApiBase


class DiscountBase(SaleApiBase):
    def with_discount(self, value, user=None, **over):
        line = self.api_line(discount_amount=value)
        body = self.payload([line], **over)
        return self.create(user or self.seller, body)

    def assert_bad(self, response):
        self.assertEqual(response.status_code, 400, response.data)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))


class DiscountPermissionTests(DiscountBase):
    def test_discounter_can_apply(self):
        response = self.with_discount(10000, self.discounter)
        self.assertEqual(response.status_code, 201, response.data)

    def test_owner_can_apply(self):
        response = self.with_discount(10000, self.owner)
        self.assertEqual(response.status_code, 201, response.data)

    def test_seller_without_discount_permission_gets_403(self):
        response = self.with_discount(10000)
        self.assertEqual(response.status_code, 403, response.data)

    def test_denied_discount_creates_nothing(self):
        self.with_discount(10000)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))
        logs = AuditLog.objects.filter(action="invoice.issued")
        self.assertFalse(logs.exists())

    def test_discount_on_a_later_row_is_also_denied(self):
        rows = [self.api_line(), self.api_line(discount_amount=5000)]
        response = self.create(self.seller, self.payload(rows))
        self.assertEqual(response.status_code, 403, response.data)
        self.assert_nothing_sold()

    def test_zero_number_needs_no_permission(self):
        response = self.with_discount(0)
        self.assertEqual(response.status_code, 201, response.data)

    def test_zero_text_needs_no_permission(self):
        response = self.with_discount("0")
        self.assertEqual(response.status_code, 201, response.data)

    def test_viewer_gets_403(self):
        response = self.with_discount(10000, self.viewer)
        self.assertEqual(response.status_code, 403, response.data)

    def test_discount_permission_alone_cannot_create(self):
        user, _ = add_member(self.store, [DISCOUNT])
        response = self.with_discount(10000, user)
        self.assertEqual(response.status_code, 403, response.data)
        self.assert_nothing_sold()


class DiscountValueTests(DiscountBase):
    def test_discount_is_saved(self):
        response = self.with_discount(10000, self.discounter)
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertEqual(data["discount_total"], 10000)
        self.assertEqual(data["total"], 190000)
        self.assertEqual(data["lines"][0]["discount_amount"], 10000)

    def test_text_value_gives_400_not_403(self):
        self.assert_bad(self.with_discount("abc"))

    def test_negative_value_gives_400_not_403(self):
        self.assert_bad(self.with_discount(-5))

    def test_fractional_value_gives_400_not_403(self):
        self.assert_bad(self.with_discount("0.5"))

    def test_underscore_value_gives_400_not_403(self):
        self.assert_bad(self.with_discount("1_000"))

    def test_boolean_value_gives_400_not_403(self):
        self.assert_bad(self.with_discount(True))

    def test_huge_value_gives_400_not_500(self):
        self.assert_bad(self.with_discount("1e40"))

    def test_bad_value_is_400_even_with_permission(self):
        response = self.with_discount("abc", self.discounter)
        self.assert_bad(response)

    def test_validation_comes_before_the_permission_check(self):
        response = self.with_discount(10000, foo=1)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("foo", details(response))
        self.assert_nothing_sold()