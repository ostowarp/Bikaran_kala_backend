"""Shared setup of the invoice selector tests."""
from apps.access.factories import make_store, make_user
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.tests.test_services_online import OnlineBase


class SelectorBase(OnlineBase):
    """Store A (self.store), store B (self.other) and a third store."""

    def setUp(self):
        super().setUp()
        _owner, self.other = make_store()
        self.other_warehouse = make_warehouse(self.other)
        self.other_item = self.make_item(store=self.other)
        _owner, self.third = make_store()
        self.other_buyer = make_user()

    def other_sale(self, kind=rules.KIND_SALE):
        """An in-store invoice of store B."""
        return self.issue(
            [self.line(self.other_item)],
            kind=kind,
            store=self.other,
            warehouse=self.other_warehouse,
        )

    def mixed_online(self):
        """One online invoice: a line of store A and a line of store B."""
        return self.issue_online(
            [
                self.online_line(self.variant, self.store),
                self.online_line(self.other_item, self.other, 200000),
            ]
        )

    @staticmethod
    def ids(rows):
        return [row.pk for row in rows]