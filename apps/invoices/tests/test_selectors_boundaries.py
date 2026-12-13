"""Tests of the date filters: an invoice exactly on the edge."""
from datetime import timedelta

from django.utils import timezone

from apps.invoices import selectors
from apps.invoices.tests.selector_base import SelectorBase


class DateEdgeTests(SelectorBase):
    def setUp(self):
        super().setUp()
        self.edge = timezone.now() - timedelta(days=5)
        step = timedelta(seconds=1)
        self.before = self.issue_one(issued_at=self.edge - step)
        self.at = self.issue_one(issued_at=self.edge)
        self.after = self.issue_one(issued_at=self.edge + step)

    def test_issued_from_includes_the_edge(self):
        rows = selectors.list_sale_invoices(
            self.store, issued_from=self.edge
        )
        self.assertCountEqual(
            self.ids(rows), [self.at.pk, self.after.pk]
        )

    def test_issued_to_includes_the_edge(self):
        rows = selectors.list_sale_invoices(
            self.store, issued_to=self.edge
        )
        self.assertCountEqual(
            self.ids(rows), [self.before.pk, self.at.pk]
        )

    def test_same_edge_on_both_ends_gives_that_invoice(self):
        rows = selectors.list_sale_invoices(
            self.store, issued_from=self.edge, issued_to=self.edge
        )
        self.assertCountEqual(self.ids(rows), [self.at.pk])