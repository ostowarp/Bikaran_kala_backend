"""Tests of the invoice number counters."""
from apps.access.factories import make_store
from apps.invoices import rules, services
from apps.invoices.models import InvoiceCounter
from apps.invoices.tests.issue_base import IssueBase


class NextNumberTests(IssueBase):
    def test_numbers_count_up_from_one(self):
        numbers = [
            services.next_number(self.store, rules.KIND_SALE)
            for _ in range(3)
        ]
        self.assertEqual(numbers, [1, 2, 3])

    def test_each_kind_has_its_own_counter(self):
        sale = services.next_number(self.store, rules.KIND_SALE)
        sale_again = services.next_number(self.store, rules.KIND_SALE)
        pos = services.next_number(self.store, rules.KIND_POS)
        purchase = services.next_number(self.store, rules.KIND_PURCHASE)
        self.assertEqual((sale, sale_again, pos, purchase), (1, 2, 1, 1))

    def test_each_store_has_its_own_counter(self):
        _owner, other = make_store()
        services.next_number(self.store, rules.KIND_SALE)
        services.next_number(self.store, rules.KIND_SALE)
        self.assertEqual(services.next_number(other, rules.KIND_SALE), 1)

    def test_platform_counter_is_separate(self):
        services.next_number(self.store, rules.KIND_SALE)
        first = services.next_number(None, rules.KIND_ONLINE)
        second = services.next_number(None, rules.KIND_ONLINE)
        self.assertEqual((first, second), (1, 2))
        self.assertEqual(
            services.next_number(self.store, rules.KIND_SALE), 2
        )

    def test_wrong_scope_raises(self):
        samples = [
            (None, rules.KIND_SALE),
            (self.store, rules.KIND_ONLINE),
            (self.store, "unknown"),
            (None, "unknown"),
        ]
        for store, kind in samples:
            with self.subTest(kind=kind, has_store=store is not None):
                with self.assertRaises(ValueError):
                    services.next_number(store, kind)
        self.assertEqual(InvoiceCounter.objects.count(), 0)

    def test_existing_counter_continues(self):
        InvoiceCounter.objects.create(
            store=self.store, kind=rules.KIND_SALE, last_number=41
        )
        number = services.next_number(self.store, rules.KIND_SALE)
        self.assertEqual(number, 42)
        counter = InvoiceCounter.objects.get(
            store=self.store, kind=rules.KIND_SALE
        )
        self.assertEqual(counter.last_number, 42)