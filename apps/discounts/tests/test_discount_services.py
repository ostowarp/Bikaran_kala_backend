from datetime import datetime, timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.access.factories import make_store
from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
    ImmutableFieldError,
)
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, StoreCategory, StoreProduct
from apps.core.models import AuditLog
from apps.discounts.models import Discount
from apps.discounts.store_discounts.services import create_discount, update_discount

from .base import DiscountTestBase

CREATED = "discounts.discount_created"
UPDATED = "discounts.discount_updated"


class DiscountServiceTestBase(DiscountTestBase):
    def setUp(self):
        super().setUp()
        self.other_owner, self.other_store = make_store()
        other_product = make_product(
            store=self.other_store,
            created_by=self.other_owner,
            name="Other Item",
            status=CatalogProduct.Status.APPROVED,
        )
        other_variant = make_variant(other_product, name="Base", is_default=True)
        self.foreign_offer = StoreProduct.objects.create(
            store=self.other_store,
            variant=other_variant,
            created_by=self.other_owner,
        )
        self.foreign_shelf = StoreCategory.objects.create(
            store=self.other_store, name="Other shelf"
        )

    def create(self, **values):
        values.setdefault("actor", self.owner)
        values.setdefault("store", self.store)
        values.setdefault("percent", 10)
        if "store_product" not in values and "store_category" not in values:
            values["store_product"] = self.offer
        return create_discount(**values)

    def update(self, item, **changes):
        return update_discount(
            actor=self.owner, store=self.store, discount=item, **changes
        )


class CreateDiscountTests(DiscountServiceTestBase):
    def test_create_for_store_product_saves_and_logs(self):
        item = self.create()
        item.refresh_from_db()
        self.assertEqual(item.store_product, self.offer)
        self.assertIsNone(item.store_category)
        self.assertEqual(item.created_by, self.owner)
        self.assertEqual(item.channel, Discount.Channel.ALL)
        log = AuditLog.objects.get(action=CREATED)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.target_type, "discounts.discount")
        self.assertEqual(log.target_id, str(item.pk))
        self.assertEqual(log.metadata["percent"], 10)
        self.assertEqual(log.metadata["store_product_id"], self.offer.pk)
        self.assertIsNone(log.metadata["store_category_id"])

    def test_create_for_store_category(self):
        item = self.create(store_category=self.shelf, percent=30)
        self.assertEqual(item.store_category, self.shelf)
        self.assertIsNone(item.store_product)
        log = AuditLog.objects.get(action=CREATED)
        self.assertEqual(log.metadata["store_category_id"], self.shelf.pk)

    def test_exactly_one_target_is_required(self):
        with self.assertRaises(CatalogValidationError):
            create_discount(actor=self.owner, store=self.store, percent=10)
        with self.assertRaises(CatalogValidationError):
            self.create(store_product=self.offer, store_category=self.shelf)
        self.assertEqual(Discount.objects.count(), 0)

    def test_targets_of_other_store_are_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.create(store_product=self.foreign_offer)
        with self.assertRaises(CatalogValidationError):
            self.create(store_category=self.foreign_shelf)
        self.assertEqual(Discount.objects.count(), 0)

    def test_bad_percent_is_rejected(self):
        for bad in (0, 100, -5, True, False, "10", 10.5, None):
            with self.subTest(percent=bad):
                with self.assertRaises(CatalogValidationError):
                    self.create(percent=bad)
        self.assertEqual(Discount.objects.count(), 0)

    def test_percent_edges_are_accepted(self):
        for good in (1, 99):
            with self.subTest(percent=good):
                self.assertEqual(self.create(percent=good).percent, good)

    def test_bad_channel_is_rejected(self):
        for bad in ("pos", "", None, "ALL"):
            with self.subTest(channel=bad):
                with self.assertRaises(CatalogValidationError):
                    self.create(channel=bad)

    def test_every_channel_is_accepted(self):
        for channel in Discount.Channel.values:
            with self.subTest(channel=channel):
                self.assertEqual(self.create(channel=channel).channel, channel)

    def test_wrong_time_type_is_rejected(self):
        bad_values = (datetime.now(), "2030-01-01", 12345)
        for bad in bad_values:
            with self.subTest(value=bad):
                with self.assertRaises(CatalogValidationError):
                    self.create(starts_at=bad)
                with self.assertRaises(CatalogValidationError):
                    self.create(ends_at=bad)

    def test_end_in_past_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.create(ends_at=timezone.now() - timedelta(hours=1))

    def test_end_not_after_start_is_rejected(self):
        now = timezone.now()
        later = now + timedelta(days=2)
        with self.assertRaises(CatalogValidationError):
            self.create(starts_at=later, ends_at=now + timedelta(days=1))
        with self.assertRaises(CatalogValidationError):
            self.create(starts_at=later, ends_at=later)

    def test_future_period_is_saved_and_logged_as_text(self):
        now = timezone.now()
        starts = now + timedelta(days=1)
        ends = now + timedelta(days=2)
        item = self.create(starts_at=starts, ends_at=ends)
        item.refresh_from_db()
        self.assertEqual(item.starts_at, starts)
        self.assertEqual(item.ends_at, ends)
        log = AuditLog.objects.get(action=CREATED)
        self.assertEqual(log.metadata["starts_at"], starts.isoformat())
        self.assertEqual(log.metadata["ends_at"], ends.isoformat())

    def test_failed_create_writes_no_log(self):
        with self.assertRaises(CatalogValidationError):
            self.create(percent=0)
        self.assertEqual(AuditLog.objects.filter(action=CREATED).count(), 0)


class UpdateDiscountTests(DiscountServiceTestBase):
    def test_update_changes_fields_and_logs_old_and_new(self):
        item = self.discount()
        self.update(item, percent=20, channel=Discount.Channel.MARKETPLACE)
        item.refresh_from_db()
        self.assertEqual(item.percent, 20)
        self.assertEqual(item.channel, Discount.Channel.MARKETPLACE)
        log = AuditLog.objects.get(action=UPDATED)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_id, str(item.pk))
        self.assertEqual(
            log.metadata["changed"],
            {"percent": [10, 20], "channel": ["all", "marketplace"]},
        )

    def test_update_without_real_change_writes_no_log(self):
        item = self.discount()
        self.update(item, percent=10)
        self.assertEqual(AuditLog.objects.filter(action=UPDATED).count(), 0)

    def test_expired_discount_can_be_deactivated(self):
        now = timezone.now()
        item = self.discount(
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1)
        )
        self.update(item, is_active=False)
        item.refresh_from_db()
        self.assertFalse(item.is_active)

    def test_new_end_in_past_is_rejected(self):
        item = self.discount()
        with self.assertRaises(CatalogValidationError):
            self.update(item, ends_at=timezone.now() - timedelta(hours=1))
        item.refresh_from_db()
        self.assertIsNone(item.ends_at)

    def test_update_checks_period_with_existing_values(self):
        now = timezone.now()
        item = self.discount(starts_at=now + timedelta(days=1))
        with self.assertRaises(CatalogValidationError):
            self.update(item, ends_at=now + timedelta(hours=12))
        item.refresh_from_db()
        self.assertIsNone(item.ends_at)

    def test_target_and_store_cannot_be_changed(self):
        item = self.discount()
        cases = {
            "store_product": self.foreign_offer,
            "store_category": self.shelf,
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                with self.assertRaises(ImmutableFieldError):
                    self.update(item, **{field: value})

    def test_unknown_field_is_rejected(self):
        item = self.discount()
        with self.assertRaises(CatalogValidationError):
            self.update(item, color="red")

    def test_bad_values_are_rejected(self):
        item = self.discount()
        cases = (
            ("percent", 0),
            ("percent", 100),
            ("percent", True),
            ("channel", "pos"),
            ("is_active", "yes"),
            ("starts_at", "2030-01-01"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                with self.assertRaises(CatalogValidationError):
                    self.update(item, **{field: value})
        item.refresh_from_db()
        self.assertEqual(item.percent, 10)
        self.assertEqual(item.channel, Discount.Channel.ALL)
        self.assertTrue(item.is_active)

    def test_discount_of_other_store_is_not_found(self):
        item = self.discount()
        with self.assertRaises(CatalogItemNotFoundError):
            update_discount(
                actor=self.other_owner,
                store=self.other_store,
                discount=item,
                percent=50,
            )
        item.refresh_from_db()
        self.assertEqual(item.percent, 10)

    def test_end_time_can_be_cleared(self):
        ends = timezone.now() + timedelta(days=1)
        item = self.discount(ends_at=ends)
        self.update(item, ends_at=None)
        item.refresh_from_db()
        self.assertIsNone(item.ends_at)
        log = AuditLog.objects.get(action=UPDATED)
        self.assertEqual(log.metadata["changed"]["ends_at"], [ends.isoformat(), None])

    def test_update_locks_the_row(self):
        item = self.discount()
        with CaptureQueriesContext(connection) as queries:
            self.update(item, percent=15)
        self.assertTrue(any("FOR UPDATE" in q["sql"] for q in queries))