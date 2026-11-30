from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.discounts.models import Discount

from .base import DiscountTestBase


class DiscountModelTests(DiscountTestBase):
    def test_create_for_store_product_uses_defaults(self):
        item = self.discount()
        item.refresh_from_db()
        self.assertEqual(item.store_product, self.offer)
        self.assertIsNone(item.store_category)
        self.assertEqual(item.channel, Discount.Channel.ALL)
        self.assertTrue(item.is_active)
        self.assertIsNone(item.starts_at)
        self.assertIsNone(item.ends_at)

    def test_create_for_store_category(self):
        item = self.discount(store_category=self.shelf, percent=25)
        item.refresh_from_db()
        self.assertEqual(item.store_category, self.shelf)
        self.assertIsNone(item.store_product)
        self.assertEqual(item.percent, 25)

    def test_target_is_required(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.discount(store_product=None)

    def test_two_targets_are_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.discount(store_product=self.offer, store_category=self.shelf)

    def test_percent_must_be_between_1_and_99_in_database(self):
        for bad in (0, 100):
            with self.subTest(percent=bad):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.discount(percent=bad)
        for good in (1, 99):
            with self.subTest(percent=good):
                self.assertEqual(self.discount(percent=good).percent, good)

    def test_validators_reject_bad_percent(self):
        for bad in (0, 100):
            with self.subTest(percent=bad):
                item = Discount(
                    store=self.store,
                    store_product=self.offer,
                    created_by=self.owner,
                    percent=bad,
                )
                with self.assertRaises(ValidationError) as caught:
                    item.full_clean()
                self.assertIn("percent", caught.exception.error_dict)

    def test_end_must_be_after_start(self):
        now = timezone.now()
        cases = {
            "end_before_start": (now + timedelta(days=1), now),
            "end_equals_start": (now, now),
        }
        for label, (starts, ends) in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.discount(starts_at=starts, ends_at=ends)
        ok = self.discount(starts_at=now, ends_at=now + timedelta(days=1))
        self.assertIsNotNone(ok.pk)

    def test_open_ended_times_are_allowed(self):
        now = timezone.now()
        only_start = self.discount(starts_at=now)
        only_end = self.discount(ends_at=now + timedelta(days=1))
        self.assertIsNone(only_start.ends_at)
        self.assertIsNone(only_end.starts_at)

    def test_target_cannot_be_deleted_while_discount_exists(self):
        item = self.discount()
        with self.assertRaises(ProtectedError):
            self.offer.delete()
        item.delete()
        self.offer.delete()