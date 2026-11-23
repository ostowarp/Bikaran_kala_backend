from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store
from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.models import TaxRate


class TaxClassModelTests(TestCase):
    def test_name_is_unique_within_store(self):
        _owner, store = make_store()
        make_tax_class(store=store, name="معاف")

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_class(store=store, name="معاف")

    def test_same_name_is_allowed_in_different_stores(self):
        _owner_1, store_1 = make_store()
        _owner_2, store_2 = make_store()

        first = make_tax_class(store=store_1, name="معاف")
        second = make_tax_class(store=store_2, name="معاف")

        self.assertNotEqual(first.store_id, second.store_id)

    def test_class_with_tax_history_cannot_be_deleted(self):
        tax_class = make_tax_class()
        make_tax_rate(tax_class=tax_class)

        with self.assertRaises(ProtectedError):
            tax_class.delete()


class TaxRateModelTests(TestCase):
    def test_same_class_and_time_is_rejected(self):
        tax_class = make_tax_class()
        moment = timezone.now() - timedelta(hours=1)

        make_tax_rate(tax_class=tax_class, effective_from=moment)

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_rate(tax_class=tax_class, effective_from=moment)

    def test_same_time_for_different_classes_is_allowed(self):
        moment = timezone.now() - timedelta(hours=1)

        first = make_tax_rate(tax_class=make_tax_class(), effective_from=moment)
        second = make_tax_rate(tax_class=make_tax_class(), effective_from=moment)

        self.assertNotEqual(first.tax_class_id, second.tax_class_id)

    def test_in_store_and_online_rates_are_stored_separately(self):
        rate = make_tax_rate(
            tax_class=make_tax_class(),
            rate_percent_in_store=Decimal("9"),
            rate_percent_online=Decimal("10"),
        )
        rate.refresh_from_db()

        self.assertEqual(rate.rate_percent_in_store, Decimal("9.00"))
        self.assertEqual(rate.rate_percent_online, Decimal("10.00"))

    def test_in_store_rate_must_be_between_zero_and_one_hundred(self):
        tax_class = make_tax_class()
        now = timezone.now()

        zero = make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("0"),
            rate_percent_online=Decimal("10"),
            effective_from=now - timedelta(days=4),
        )
        maximum = make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("100"),
            rate_percent_online=Decimal("10"),
            effective_from=now - timedelta(days=3),
        )

        self.assertEqual(zero.rate_percent_in_store, Decimal("0.00"))
        self.assertEqual(maximum.rate_percent_in_store, Decimal("100.00"))

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_rate(
                tax_class=tax_class,
                rate_percent_in_store=Decimal("100.01"),
                rate_percent_online=Decimal("10"),
                effective_from=now - timedelta(days=2),
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_rate(
                tax_class=tax_class,
                rate_percent_in_store=Decimal("-0.01"),
                rate_percent_online=Decimal("10"),
                effective_from=now - timedelta(days=1),
            )

    def test_online_rate_must_be_between_zero_and_one_hundred(self):
        tax_class = make_tax_class()
        now = timezone.now()

        zero = make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("10"),
            rate_percent_online=Decimal("0"),
            effective_from=now - timedelta(days=4),
        )
        maximum = make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("10"),
            rate_percent_online=Decimal("100"),
            effective_from=now - timedelta(days=3),
        )

        self.assertEqual(zero.rate_percent_online, Decimal("0.00"))
        self.assertEqual(maximum.rate_percent_online, Decimal("100.00"))

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_rate(
                tax_class=tax_class,
                rate_percent_in_store=Decimal("10"),
                rate_percent_online=Decimal("100.01"),
                effective_from=now - timedelta(days=2),
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_tax_rate(
                tax_class=tax_class,
                rate_percent_in_store=Decimal("10"),
                rate_percent_online=Decimal("-0.01"),
                effective_from=now - timedelta(days=1),
            )

    def test_history_is_ordered_newest_first(self):
        tax_class = make_tax_class()
        now = timezone.now()

        old = make_tax_rate(
            tax_class=tax_class,
            effective_from=now - timedelta(hours=2),
        )
        new = make_tax_rate(
            tax_class=tax_class,
            effective_from=now - timedelta(hours=1),
        )

        self.assertEqual(
            list(TaxRate.objects.filter(tax_class=tax_class)),
            [new, old],
        )