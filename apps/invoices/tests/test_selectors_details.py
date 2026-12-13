"""Tests of the single-invoice selectors and the seller share."""
from apps.invoices import rules, selectors
from apps.invoices.tests.selector_base import SelectorBase

ZERO_SHARE = {
    "line_count": 0,
    "discount_total": 0,
    "tax_total": 0,
    "total": 0,
    "subtotal": 0,
}


class GetStoreInvoiceTests(SelectorBase):
    def test_own_invoice_is_found(self):
        sale = self.issue_one()
        found = selectors.get_store_invoice(
            self.store, sale.pk, kinds=selectors.SALE_KINDS
        )
        self.assertEqual(found, sale)

    def test_invoice_of_another_store_is_none(self):
        theirs = self.other_sale()
        found = selectors.get_store_invoice(
            self.store, theirs.pk, kinds=selectors.SALE_KINDS
        )
        self.assertIsNone(found)

    def test_other_kind_is_none(self):
        purchase = self.issue_one(kind=rules.KIND_PURCHASE)
        sale_kinds = selectors.SALE_KINDS
        found = selectors.get_store_invoice(
            self.store, purchase.pk, kinds=sale_kinds
        )
        self.assertIsNone(found)
        found = selectors.get_store_invoice(
            self.store, purchase.pk, kinds=(rules.KIND_PURCHASE,)
        )
        self.assertEqual(found, purchase)

    def test_online_invoice_is_none(self):
        online = self.issue_online()
        found = selectors.get_store_invoice(
            self.store, online.pk, kinds=selectors.STORE_KINDS
        )
        self.assertIsNone(found)

    def test_unknown_id_is_none(self):
        sale = self.issue_one()
        found = selectors.get_store_invoice(
            self.store, sale.pk + 1000, kinds=selectors.STORE_KINDS
        )
        self.assertIsNone(found)

    def test_online_or_unknown_kind_is_an_error(self):
        sale = self.issue_one()
        for kinds in ((rules.KIND_ONLINE,), ("unknown",)):
            with self.subTest(kinds=kinds):
                with self.assertRaises(ValueError):
                    selectors.get_store_invoice(
                        self.store, sale.pk, kinds=kinds
                    )


class GetOnlineInvoiceTests(SelectorBase):
    def test_store_sees_only_invoices_with_its_lines(self):
        only_a = self.issue_online()
        both = self.mixed_online()
        get = selectors.get_store_online_invoice
        self.assertEqual(get(self.store, only_a.pk), only_a)
        self.assertEqual(get(self.store, both.pk), both)
        self.assertEqual(get(self.other, both.pk), both)
        self.assertIsNone(get(self.other, only_a.pk))
        self.assertIsNone(get(self.third, both.pk))

    def test_store_online_lookup_ignores_store_invoices(self):
        sale = self.issue_one()
        found = selectors.get_store_online_invoice(self.store, sale.pk)
        self.assertIsNone(found)

    def test_platform_sees_online_invoices_only(self):
        online = self.issue_online()
        sale = self.issue_one()
        get = selectors.get_platform_online_invoice
        self.assertEqual(get(online.pk), online)
        self.assertIsNone(get(sale.pk))

    def test_buyer_sees_only_own_invoices(self):
        mine = self.issue_online()
        sale = self.issue_one()
        get = selectors.get_buyer_online_invoice
        self.assertEqual(get(self.buyer, mine.pk), mine)
        self.assertIsNone(get(self.other_buyer, mine.pk))
        self.assertIsNone(get(self.buyer, sale.pk))


class SellerShareTests(SelectorBase):
    def taxed_invoice(self):
        """Store A: 100000 with 20% online tax. Store B: 200000."""
        taxed = self.make_item(tax_class=self.tax_class("9", online="20"))
        return self.issue_online(
            [
                self.online_line(taxed, self.store),
                self.online_line(self.other_item, self.other, 200000),
            ]
        )

    def test_each_seller_gets_only_its_own_lines(self):
        invoice = self.mixed_online()
        mine = selectors.seller_lines(invoice, self.store)
        theirs = selectors.seller_lines(invoice, self.other)
        none = selectors.seller_lines(invoice, self.third)
        self.assertEqual([x.position for x in mine], [1])
        self.assertEqual([x.seller_store for x in mine], [self.store])
        self.assertEqual([x.position for x in theirs], [2])
        self.assertEqual([x.seller_store for x in theirs], [self.other])
        self.assertEqual(list(none), [])

    def test_share_of_each_seller(self):
        invoice = self.taxed_invoice()
        share_a = selectors.seller_share(invoice, self.store)
        share_b = selectors.seller_share(invoice, self.other)
        self.assertEqual(
            share_a,
            {
                "line_count": 1,
                "discount_total": 0,
                "tax_total": 20000,
                "total": 120000,
                "subtotal": 100000,
            },
        )
        self.assertEqual(
            share_b,
            {
                "line_count": 1,
                "discount_total": 0,
                "tax_total": 0,
                "total": 200000,
                "subtotal": 200000,
            },
        )
        self.assertEqual(share_a["total"] + share_b["total"], invoice.total)
        self.assertEqual(
            share_a["tax_total"] + share_b["tax_total"], invoice.tax_total
        )
        self.assertEqual(
            share_a["subtotal"] + share_b["subtotal"], invoice.subtotal
        )

    def test_share_of_a_single_seller_equals_the_invoice(self):
        taxed = self.make_item(tax_class=self.tax_class("9", online="20"))
        line = self.line(
            taxed,
            2,
            500000,
            discount_amount=100000,
            seller_store=self.store,
        )
        invoice = self.issue_online([line])
        share = selectors.seller_share(invoice, self.store)
        self.assertEqual(share["line_count"], 1)
        self.assertEqual(share["discount_total"], invoice.discount_total)
        self.assertEqual(share["tax_total"], invoice.tax_total)
        self.assertEqual(share["total"], invoice.total)
        self.assertEqual(share["subtotal"], invoice.subtotal)
        self.assertEqual(share["discount_total"], 100000)

    def test_share_of_a_store_without_lines_is_zero(self):
        invoice = self.mixed_online()
        share = selectors.seller_share(invoice, self.third)
        self.assertEqual(share, ZERO_SHARE)