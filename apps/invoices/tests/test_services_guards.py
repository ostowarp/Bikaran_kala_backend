"""Tests of issue_invoice: header rules, notes, rollback and audit."""
from unittest.mock import patch

from apps.access.factories import make_store
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules, services
from apps.invoices.models import Invoice, InvoiceCounter, InvoiceLine
from apps.invoices.tests.test_services_header import HeaderBase


class HeaderGuardTests(HeaderBase):
    def other_warehouse(self):
        _owner, other = make_store()
        return make_warehouse(other)

    def test_pos_invoice_takes_no_party(self):
        party = self.make_party_of()
        self.assert_rejected("invoice", kind=rules.KIND_POS, party=party)

    def test_sale_needs_a_warehouse_of_the_same_store(self):
        self.assert_rejected("lines", warehouse=self.other_warehouse())

    def test_purchase_rejects_a_warehouse_of_another_store(self):
        self.assert_rejected(
            "invoice",
            kind=rules.KIND_PURCHASE,
            warehouse=self.other_warehouse(),
        )

    def test_unknown_kind_is_rejected(self):
        self.assert_rejected("invoice", kind="unknown")

    def test_store_invoice_needs_a_store(self):
        self.assert_rejected("invoice", store=None)

    def test_receiver_is_only_for_online(self):
        for value in ({}, {"name": "Ali"}):
            with self.subTest(receiver=value):
                self.assert_rejected("receiver", receiver=value)

    def test_prices_include_tax_is_only_for_online(self):
        for value in (True, False):
            with self.subTest(value=value):
                self.assert_rejected(
                    "prices_include_tax", prices_include_tax=value
                )

    def test_each_kind_counts_on_its_own(self):
        kinds = [
            rules.KIND_SALE,
            rules.KIND_SALE,
            rules.KIND_POS,
            rules.KIND_PURCHASE,
        ]
        numbers = [self.issue_one(kind=kind).number for kind in kinds]
        self.assertEqual(numbers, [1, 2, 1, 1])

    def test_each_store_counts_on_its_own(self):
        self.issue_one()
        _owner, other = make_store()
        warehouse = make_warehouse(other)
        item = self.make_item(store=other)
        invoice = self.issue(
            [self.line(item)], store=other, warehouse=warehouse
        )
        self.assertEqual(invoice.number, 1)


class NoteTests(HeaderBase):
    def test_note_is_trimmed(self):
        invoice = self.issue_one(note="  hello  ")
        self.assertEqual(invoice.note, "hello")

    def test_blank_note_becomes_empty(self):
        for note in (None, "", "   "):
            with self.subTest(note=note):
                self.assertEqual(self.issue_one(note=note).note, "")

    def test_note_at_the_limit_is_kept(self):
        invoice = self.issue_one(note="x" * rules.MAX_NOTE_LENGTH)
        self.assertEqual(len(invoice.note), rules.MAX_NOTE_LENGTH)

    def test_too_long_note_is_rejected(self):
        note = "x" * (rules.MAX_NOTE_LENGTH + 1)
        self.assert_rejected("note", note=note)


class AtomicTests(HeaderBase):
    def test_actor_is_required(self):
        with self.assertRaises(ValueError):
            self.issue_one(actor=None)
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)

    def test_failure_after_the_number_rolls_everything_back(self):
        failing = patch(
            "apps.invoices.services.log_event",
            side_effect=RuntimeError("boom"),
        )
        with failing:
            with self.assertRaises(RuntimeError):
                self.issue_one()
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceLine.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        self.assertEqual(self.issue_one().number, 1)

    def test_audit_event_is_logged(self):
        with patch("apps.invoices.services.log_event") as logged:
            invoice = self.issue_one()
        logged.assert_called_once()
        call = logged.call_args.kwargs
        self.assertEqual(services.ISSUED, "invoice.issued")
        self.assertEqual(call["action"], services.ISSUED)
        self.assertEqual(call["actor"], self.actor)
        self.assertEqual(call["store"], self.store)
        self.assertEqual(call["target"], invoice)
        expected = {
            "kind": rules.KIND_SALE,
            "number": 1,
            "line_count": 1,
            "total": 100000,
            "shipping_total": 0,
        }
        self.assertEqual(call["metadata"], expected)