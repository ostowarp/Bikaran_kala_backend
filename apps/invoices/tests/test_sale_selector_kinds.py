"""Tests of the kinds filter and of the sale reads."""
from apps.invoices import rules, selectors
from apps.invoices.sales import selectors as sale_selectors
from apps.invoices.tests.selector_base import SelectorBase

SALE = (rules.KIND_SALE,)
POS = (rules.KIND_POS,)


class SaleKindsTests(SelectorBase):
    def test_default_holds_sale_and_pos(self):
        sale = self.issue_one()
        pos = self.issue_one(kind=rules.KIND_POS)
        rows = selectors.list_sale_invoices(self.store)
        self.assertEqual(self.ids(rows), [pos.pk, sale.pk])

    def test_kinds_sale_only(self):
        sale = self.issue_one()
        self.issue_one(kind=rules.KIND_POS)
        rows = selectors.list_sale_invoices(self.store, kinds=SALE)
        self.assertEqual(self.ids(rows), [sale.pk])

    def test_kinds_pos_only(self):
        self.issue_one()
        pos = self.issue_one(kind=rules.KIND_POS)
        rows = selectors.list_sale_invoices(self.store, kinds=POS)
        self.assertEqual(self.ids(rows), [pos.pk])

    def test_other_kinds_raise(self):
        samples = [
            (rules.KIND_PURCHASE,),
            (rules.KIND_ONLINE,),
            (rules.KIND_SALE, rules.KIND_PURCHASE),
            ("nope",),
        ]
        for kinds in samples:
            with self.subTest(kinds=kinds):
                with self.assertRaises(ValueError):
                    selectors.list_sale_invoices(self.store, kinds=kinds)

    def test_kinds_works_with_other_filters(self):
        sale = self.issue_one()
        self.issue_one(kind=rules.KIND_POS)
        rows = selectors.list_sale_invoices(
            self.store, kinds=SALE, number=1
        )
        self.assertEqual(self.ids(rows), [sale.pk])


class SaleReadTests(SelectorBase):
    def test_list_holds_sale_of_the_store_only(self):
        sale = self.issue_one()
        self.issue_one(kind=rules.KIND_POS)
        self.issue_one(kind=rules.KIND_PURCHASE)
        self.other_sale()
        rows = sale_selectors.list_invoices(self.store)
        self.assertEqual(self.ids(rows), [sale.pk])

    def test_list_passes_the_filters(self):
        self.issue_one()
        second = self.issue_one()
        rows = sale_selectors.list_invoices(self.store, number=2)
        self.assertEqual(self.ids(rows), [second.pk])

    def test_get_finds_a_sale(self):
        sale = self.issue_one()
        found = sale_selectors.get_invoice(self.store, sale.pk)
        self.assertEqual(found.pk, sale.pk)

    def test_get_refuses_other_kinds_and_stores(self):
        pos = self.issue_one(kind=rules.KIND_POS)
        purchase = self.issue_one(kind=rules.KIND_PURCHASE)
        foreign = self.other_sale()
        for invoice_id in (pos.pk, purchase.pk, foreign.pk, 999999999):
            with self.subTest(invoice_id=invoice_id):
                found = sale_selectors.get_invoice(self.store, invoice_id)
                self.assertIsNone(found)