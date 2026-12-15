"""Rule of the warehouse of one invoice line."""
import unittest

from apps.invoices import rules


class LineWarehouseRuleTests(unittest.TestCase):
    """Store 7 owns warehouse 1, store 8 owns the rival."""

    @staticmethod
    def check(**over):
        values = {
            "kind": rules.KIND_SALE,
            "store_id": 7,
            "warehouse_id": 1,
            "warehouse_store_id": 7,
            "warehouse_is_active": True,
        }
        rules.validate_line_warehouse(**{**values, **over})

    def assert_refused(self, **over):
        with self.assertRaises(rules.InvoiceRuleError):
            self.check(**over)

    def test_sale_from_an_active_warehouse_of_the_store(self):
        self.check()

    def test_sale_without_a_warehouse_raises(self):
        self.assert_refused(
            warehouse_id=None,
            warehouse_store_id=None,
            warehouse_is_active=None,
        )

    def test_sale_from_a_warehouse_of_another_store_raises(self):
        self.assert_refused(warehouse_store_id=8)

    def test_sale_from_an_inactive_warehouse_raises(self):
        self.assert_refused(warehouse_is_active=False)

    def test_sale_with_unknown_activity_raises(self):
        self.assert_refused(warehouse_is_active=None)

    def test_sale_without_a_store_raises(self):
        self.assert_refused(store_id=None, warehouse_store_id=None)

    def test_purchase_line_with_a_warehouse_raises(self):
        self.assert_refused(kind=rules.KIND_PURCHASE)

    def test_purchase_line_without_a_warehouse_is_fine(self):
        self.check(
            kind=rules.KIND_PURCHASE,
            warehouse_id=None,
            warehouse_store_id=None,
            warehouse_is_active=None,
        )

    def test_online_line_without_a_warehouse_raises(self):
        self.assert_refused(
            kind=rules.KIND_ONLINE,
            store_id=None,
            warehouse_id=None,
            warehouse_store_id=None,
            warehouse_is_active=None,
        )

    def test_online_line_takes_an_active_warehouse_of_any_store(self):
        for owner in (7, 8, None):
            with self.subTest(owner=owner):
                self.check(
                    kind=rules.KIND_ONLINE,
                    store_id=None,
                    warehouse_store_id=owner,
                )

    def test_online_line_from_an_inactive_warehouse_raises(self):
        self.assert_refused(
            kind=rules.KIND_ONLINE,
            store_id=None,
            warehouse_is_active=False,
        )

    def test_unknown_kind_raises(self):
        self.assert_refused(kind="bogus")

    def test_pos_line_follows_the_sale_rule(self):
        self.check(kind=rules.KIND_POS)
        self.assert_refused(kind=rules.KIND_POS, warehouse_store_id=8)
        self.assert_refused(kind=rules.KIND_POS, warehouse_is_active=False)
        self.assert_refused(
            kind=rules.KIND_POS,
            warehouse_id=None,
            warehouse_store_id=None,
            warehouse_is_active=None,
        )