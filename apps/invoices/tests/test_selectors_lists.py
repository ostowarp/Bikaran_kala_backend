"""Tests of the invoice list selectors: scope and filters."""
from datetime import timedelta

from django.utils import timezone

from apps.invoices import rules, selectors
from apps.invoices.tests.selector_base import SelectorBase


class ListScopeTests(SelectorBase):
    def test_sale_list_holds_sale_and_pos_of_the_store_only(self):
        sale = self.issue_one()
        pos = self.issue_one(kind=rules.KIND_POS)
        self.issue_one(kind=rules.KIND_PURCHASE)
        self.other_sale()
        self.mixed_online()
        rows = selectors.list_sale_invoices(self.store)
        self.assertEqual(self.ids(rows), [pos.pk, sale.pk])

    def test_purchase_list_holds_purchases_of_the_store_only(self):
        purchase = self.issue_one(kind=rules.KIND_PURCHASE)
        self.issue_one()
        self.other_sale(kind=rules.KIND_PURCHASE)
        rows = selectors.list_purchase_invoices(self.store)
        self.assertEqual(self.ids(rows), [purchase.pk])

    def test_store_online_list_needs_a_line_of_the_store(self):
        only_a = self.issue_online()
        both = self.mixed_online()
        self.issue_one()
        self.other_sale()
        rows_a = selectors.list_store_online_invoices(self.store)
        rows_b = selectors.list_store_online_invoices(self.other)
        rows_c = selectors.list_store_online_invoices(self.third)
        self.assertEqual(self.ids(rows_a), [both.pk, only_a.pk])
        self.assertEqual(self.ids(rows_b), [both.pk])
        self.assertEqual(self.ids(rows_c), [])

    def test_store_online_list_has_no_duplicates(self):
        invoice = self.issue_online(
            [self.online_line(), self.online_line(self.make_item())]
        )
        rows = selectors.list_store_online_invoices(self.store)
        self.assertEqual(self.ids(rows), [invoice.pk])
        self.assertEqual(invoice.lines.count(), 2)

    def test_platform_list_holds_online_invoices_only(self):
        self.issue_one()
        self.issue_one(kind=rules.KIND_PURCHASE)
        self.other_sale()
        first = self.issue_online()
        second = self.mixed_online()
        rows = selectors.list_platform_online_invoices()
        self.assertEqual(self.ids(rows), [second.pk, first.pk])

    def test_buyer_list_holds_the_invoices_of_that_buyer(self):
        mine = self.issue_online()
        theirs = self.issue_online(buyer=self.other_buyer)
        self.issue_one()
        mine_rows = selectors.list_buyer_online_invoices(self.buyer)
        their_rows = selectors.list_buyer_online_invoices(self.other_buyer)
        self.assertEqual(self.ids(mine_rows), [mine.pk])
        self.assertEqual(self.ids(their_rows), [theirs.pk])


class ListFilterTests(SelectorBase):
    def test_number_filter(self):
        self.issue_one()
        second = self.issue_one()
        rows = selectors.list_sale_invoices(self.store, number=2)
        self.assertEqual(self.ids(rows), [second.pk])
        rows = selectors.list_sale_invoices(self.store, number=99)
        self.assertEqual(self.ids(rows), [])

    def test_status_filter(self):
        first = self.issue_one()
        rows = selectors.list_sale_invoices(
            self.store, status=rules.STATUS_ISSUED
        )
        self.assertEqual(self.ids(rows), [first.pk])
        rows = selectors.list_sale_invoices(self.store, status="nope")
        self.assertEqual(self.ids(rows), [])

    def test_date_filters_include_both_ends(self):
        now = timezone.now()
        old = self.issue_one(issued_at=now - timedelta(days=10))
        new = self.issue_one()
        edge = now - timedelta(days=5)
        rows = selectors.list_sale_invoices(self.store, issued_from=edge)
        self.assertEqual(self.ids(rows), [new.pk])
        rows = selectors.list_sale_invoices(self.store, issued_to=edge)
        self.assertEqual(self.ids(rows), [old.pk])
        rows = selectors.list_sale_invoices(
            self.store,
            issued_from=now - timedelta(days=20),
            issued_to=now + timedelta(days=1),
        )
        self.assertEqual(self.ids(rows), [new.pk, old.pk])

    def test_party_filter(self):
        customer = self.make_party_of()
        supplier = self.make_party_of(is_customer=False, is_supplier=True)
        sale = self.issue_one(party=customer)
        self.issue_one()
        purchase = self.issue_one(kind=rules.KIND_PURCHASE, party=supplier)
        self.issue_one(kind=rules.KIND_PURCHASE)
        rows = selectors.list_sale_invoices(self.store, party_id=customer.pk)
        self.assertEqual(self.ids(rows), [sale.pk])
        rows = selectors.list_purchase_invoices(
            self.store, party_id=supplier.pk
        )
        self.assertEqual(self.ids(rows), [purchase.pk])

    def test_search_in_name_and_phone(self):
        ali = self.make_party_of(name="Ali Rezaei", phone="09121234567")
        sara = self.make_party_of(name="Sara Karimi", phone="09350000002")
        for_ali = self.issue_one(party=ali)
        for_sara = self.issue_one(party=sara)
        self.issue_one()
        samples = [
            ("rezaei", [for_ali]),
            ("ALI rez", [for_ali]),
            ("0912123", [for_ali]),
            ("0935", [for_sara]),
            ("ali sara", []),
            ("zzz", []),
            ("\u06f0\u06f9\u06f1\u06f2", [for_ali]),
        ]
        for text, expected in samples:
            with self.subTest(search=text):
                rows = selectors.list_sale_invoices(
                    self.store, search=text
                )
                self.assertEqual(
                    self.ids(rows), [x.pk for x in expected]
                )

    def test_empty_search_changes_nothing(self):
        invoice = self.issue_one()
        for text in (None, ""):
            with self.subTest(search=text):
                rows = selectors.list_sale_invoices(
                    self.store, search=text
                )
                self.assertEqual(self.ids(rows), [invoice.pk])

    def test_search_finds_the_receiver_of_an_online_invoice(self):
        reza = self.issue_online()
        other = dict(self.receiver, name="Sara Karimi")
        self.issue_online(receiver=other)
        rows = selectors.list_platform_online_invoices(search="ahmadi")
        self.assertEqual(self.ids(rows), [reza.pk])

    def test_unknown_filter_is_an_error(self):
        with self.assertRaises(TypeError):
            selectors.list_sale_invoices(self.store, color="red")
        with self.assertRaises(TypeError):
            selectors.list_platform_online_invoices(color="red")

    def test_a_list_is_one_query(self):
        for _ in range(3):
            self.issue_one()
        with self.assertNumQueries(1):
            rows = list(selectors.list_sale_invoices(self.store))
        self.assertEqual(len(rows), 3)