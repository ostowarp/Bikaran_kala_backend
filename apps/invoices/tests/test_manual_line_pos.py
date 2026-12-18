"""Tests that a point-of-sale invoice takes no line without a variant."""
from apps.invoices import rules, services
from apps.invoices.tests.test_manual_line_issue import LinesErrorMixin, manual
from apps.invoices.tests.test_services_header import HeaderBase


class ManualPosTests(LinesErrorMixin, HeaderBase):
    def test_pos_takes_a_catalog_line(self):
        invoice = self.issue([self.line(self.variant)], kind=rules.KIND_POS)
        self.assertEqual(invoice.kind, rules.KIND_POS)

    def test_pos_rejects_the_manual_line(self):
        self.assert_lines_error(
            lambda: services.issue_invoice(
                actor=self.actor,
                kind=rules.KIND_POS,
                store=self.store,
                lines=[manual()],
            )
        )