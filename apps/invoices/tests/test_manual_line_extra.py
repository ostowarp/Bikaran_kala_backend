"""Extra tests of lines without a variant: value types, bare rows."""
from decimal import Decimal

from apps.invoices import rules, services
from apps.invoices.tests.test_manual_line_api import ManualApiBase
from apps.invoices.tests.test_manual_line_issue import manual
from apps.invoices.tests.test_services_header import HeaderBase


class ManualBareRowApiTests(ManualApiBase):
    def test_row_without_name_and_variant_is_rejected(self):
        body = self.payload([{"quantity": "1"}])
        response = self.create(body=body)
        self.assert_rejected(response, "lines")


class ManualValueTests(HeaderBase):
    def entry(self, **extra):
        row = {
            "number": 1,
            "name": "Repair",
            "unit_name": "",
            "quantity": "2",
            "unit_price": "1000.0",
            "tax_percent": 0,
        }
        row.update(extra)
        return row

    def test_line_keeps_the_cleaned_numbers(self):
        line = services._make_manual_line(self.entry(), self.store, False)
        self.assertEqual(line.quantity, Decimal("2"))
        self.assertEqual(line.unit_price, 1000)
        self.assertEqual(line.line_total, 2000)

    def test_sale_takes_a_price_with_a_zero_fraction(self):
        invoice = services.issue_invoice(
            actor=self.actor,
            kind=rules.KIND_SALE,
            store=self.store,
            lines=[manual(unit_price="1000.0")],
        )
        self.assertEqual(invoice.total, 1000)