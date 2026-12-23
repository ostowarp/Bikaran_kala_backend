"""Tests that close two gaps found by mutation run 21."""
from apps.access.factories import add_member
from apps.invoices.tests.test_online_store_cancel import StoreCancelBase
from apps.invoices.tests.test_online_store_cancel_api import StoreApiBase

VIEW = "sales.sale.view"


class OneSellerManyLinesTests(StoreCancelBase):
    def test_two_lines_of_one_seller_can_be_cancelled(self):
        second = self.offer()
        self.put(second, 10)
        rows = [self.item_row(), self.item_row(second)]
        invoice, _ref = self.place(rows, total=240000)
        _result, refunded = self.store_cancel(invoice)
        self.assertTrue(refunded)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second), 10)


class PermissionCodeTests(StoreApiBase):
    def test_view_permission_alone_gets_403(self):
        invoice = self.placed()
        viewer, _member = add_member(self.store, [VIEW])
        response = self.go(invoice.pk, user=viewer)
        self.assertEqual(response.status_code, 403)
        self.assert_still_paid(invoice)