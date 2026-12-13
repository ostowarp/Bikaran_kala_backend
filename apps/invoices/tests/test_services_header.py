"""Tests of issue_invoice: the party, the store and the warehouse."""
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.inventory.models import Warehouse
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.tests.issue_base import IssueBase
from apps.parties.models import Party
from apps.parties.tests.base import make_party
from apps.stores.models import Store, StoreStatus


class HeaderBase(IssueBase):
    """One store, one warehouse and one item to put on the invoice."""

    def setUp(self):
        super().setUp()
        self.variant = self.make_item()

    def issue_one(self, **extra):
        return self.issue([self.line(self.variant)], **extra)

    def assert_rejected(self, key, **extra):
        """The call fails under `key` and leaves nothing behind."""
        with self.assertRaises(ValidationError) as ctx:
            self.issue_one(**extra)
        self.assertEqual(list(ctx.exception.detail), [key])
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)

    def make_party_of(self, store=None, **fields):
        """A party of the store; fields are written straight to the row."""
        party = make_party(store or self.store)
        if fields:
            Party.objects.filter(pk=party.pk).update(**fields)
            party.refresh_from_db()
        return party


class PartyTests(HeaderBase):
    def test_sale_copies_name_and_phone_of_the_party(self):
        party = self.make_party_of(name="Ali Rezaei", phone="09121234567")
        invoice = self.issue_one(party=party)
        self.assertEqual(invoice.party, party)
        Party.objects.filter(pk=party.pk).update(name="Changed")
        invoice.refresh_from_db()
        self.assertEqual(invoice.counterparty_name, "Ali Rezaei")
        self.assertEqual(invoice.counterparty_phone, "09121234567")

    def test_purchase_takes_a_supplier(self):
        supplier = self.make_party_of(is_customer=False, is_supplier=True)
        invoice = self.issue_one(kind=rules.KIND_PURCHASE, party=supplier)
        self.assertEqual(invoice.kind, rules.KIND_PURCHASE)
        self.assertEqual(invoice.party, supplier)
        self.assertEqual(invoice.counterparty_name, supplier.name)

    def test_purchase_without_a_party_is_allowed(self):
        invoice = self.issue_one(kind=rules.KIND_PURCHASE)
        self.assertIsNone(invoice.party)

    def test_party_with_both_roles_fits_both_kinds(self):
        both = self.make_party_of(is_supplier=True)
        for kind in (rules.KIND_SALE, rules.KIND_PURCHASE):
            with self.subTest(kind=kind):
                invoice = self.issue_one(kind=kind, party=both)
                self.assertEqual(invoice.party, both)

    def test_party_of_another_store_is_rejected(self):
        _owner, other = make_store()
        party = self.make_party_of(store=other)
        self.assert_rejected("party", party=party)

    def test_inactive_party_is_rejected(self):
        party = self.make_party_of(is_active=False)
        self.assert_rejected("party", party=party)

    def test_sale_needs_a_customer(self):
        supplier = self.make_party_of(is_customer=False, is_supplier=True)
        self.assert_rejected("party", party=supplier)

    def test_purchase_needs_a_supplier(self):
        customer = self.make_party_of()
        self.assert_rejected(
            "party", kind=rules.KIND_PURCHASE, party=customer
        )


class StoreAndWarehouseTests(HeaderBase):
    def set_status(self, status):
        Store.objects.filter(pk=self.store.pk).update(status=status)
        self.store.refresh_from_db()

    def test_suspended_store_issues_nothing(self):
        self.set_status(StoreStatus.SUSPENDED)
        kinds = (rules.KIND_SALE, rules.KIND_POS, rules.KIND_PURCHASE)
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assert_rejected("store", kind=kind)

    def test_pending_store_can_still_issue(self):
        self.set_status(StoreStatus.PENDING)
        invoice = self.issue_one()
        self.assertEqual(invoice.store, self.store)

    def test_inactive_warehouse_is_rejected(self):
        spare = make_warehouse(self.store, name="Spare")
        Warehouse.objects.filter(pk=spare.pk).update(is_active=False)
        spare.refresh_from_db()
        self.assert_rejected("warehouse", warehouse=spare)