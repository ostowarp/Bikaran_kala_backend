from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.models import Stocktake
from apps.inventory.tests.stock.base import (
    make_movement,
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_line, make_stocktake

Status = Stocktake.Status


class StocktakeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.warehouse = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()

    def test_defaults(self):
        stocktake = make_stocktake(self.warehouse)
        self.assertEqual(stocktake.status, Status.COUNTING)
        self.assertEqual(stocktake.rejection_reason, "")
        self.assertIsNone(stocktake.submitted_at)
        self.assertIsNone(stocktake.applied_at)

    def test_rejected_without_reason_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_stocktake(self.warehouse, status=Status.REJECTED)

    def test_rejected_with_reason_is_accepted(self):
        stocktake = make_stocktake(
            self.warehouse, status=Status.REJECTED, rejection_reason="abcde"
        )
        self.assertEqual(stocktake.status, Status.REJECTED)

    def test_other_statuses_need_no_reason(self):
        for status in [s for s in Status.values if s != Status.REJECTED]:
            with self.subTest(status=status):
                make_stocktake(self.warehouse, status=status)

    def test_warehouse_with_a_stocktake_cannot_be_deleted(self):
        make_stocktake(self.warehouse)
        with self.assertRaises(ProtectedError):
            self.warehouse.delete()

    def test_stocktake_with_lines_cannot_be_deleted(self):
        stocktake = make_stocktake(self.warehouse)
        make_line(stocktake, self.variant, owner=self.store)
        with self.assertRaises(ProtectedError):
            stocktake.delete()


class StocktakeLineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.other_owner, cls.other_store = make_store()
        cls.central = make_warehouse(name="Central")
        cls.own = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()

    def test_uncounted_line_has_no_discrepancy(self):
        line = make_line(make_stocktake(self.own), self.variant, owner=self.store)
        self.assertIsNone(line.counted_quantity)
        self.assertIsNone(line.discrepancy)

    def test_zero_count_is_a_real_count(self):
        line = make_line(
            make_stocktake(self.own), self.variant,
            owner=self.store, expected="5", counted="0",
        )
        self.assertEqual(line.discrepancy, Decimal("-5"))

    def test_discrepancy_sign(self):
        cases = [("10", "8", "-2"), ("0", "3", "3"), ("5", "5", "0")]
        for expected, counted, result in cases:
            with self.subTest(expected=expected, counted=counted):
                line = make_line(
                    make_stocktake(self.own), self.variant, owner=self.store,
                    expected=expected, counted=counted,
                )
                self.assertEqual(line.discrepancy, Decimal(result))

    def test_duplicate_owned_line_is_rejected(self):
        stocktake = make_stocktake(self.own)
        make_line(stocktake, self.variant, owner=self.store)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_line(stocktake, self.variant, owner=self.store)

    def test_duplicate_platform_line_is_rejected(self):
        stocktake = make_stocktake(self.central)
        make_line(stocktake, self.variant, owner=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_line(stocktake, self.variant, owner=None)

    def test_same_variant_with_another_owner_is_allowed(self):
        stocktake = make_stocktake(self.central)
        make_line(stocktake, self.variant, owner=self.store)
        make_line(stocktake, self.variant, owner=self.other_store)
        make_line(stocktake, self.variant, owner=None)
        self.assertEqual(stocktake.lines.count(), 3)

    def test_negative_expected_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_line(
                make_stocktake(self.own), self.variant,
                owner=self.store, expected="-1",
            )

    def test_negative_counted_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_line(
                make_stocktake(self.own), self.variant,
                owner=self.store, counted="-1",
            )

    def test_line_can_point_to_the_last_movement(self):
        item = make_stock_item(self.own, self.variant, owner=self.store)
        movement = make_movement(item)
        line = make_line(
            make_stocktake(self.own), self.variant,
            owner=self.store, expected_last_movement=movement,
        )
        line.refresh_from_db()
        self.assertEqual(line.expected_last_movement_id, movement.pk)