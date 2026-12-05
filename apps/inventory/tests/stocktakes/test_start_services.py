from decimal import Decimal

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.models import Stocktake
from apps.inventory.stocktakes import rules, services
from apps.inventory.tests.stock.base import make_movement
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_stocktake
from .flow_base import StocktakeFlowBase

Status = Stocktake.Status


class StartFullTests(StocktakeFlowBase):
    def test_full_copies_every_row_even_zero(self):
        second = self.extra_variant()
        self.stock(self.wh, 10)
        self.stock(self.wh, 0, second)
        stocktake = self.start()
        self.assertEqual(stocktake.status, Status.COUNTING)
        self.assertEqual(stocktake.kind, "full")
        self.assertEqual(stocktake.created_by, self.owner)
        lines = list(stocktake.lines.all())
        self.assertEqual(
            {line.variant_id: line.expected_quantity for line in lines},
            {self.variant.pk: Decimal("10"), second.pk: Decimal("0")},
        )
        for line in lines:
            self.assertIsNone(line.counted_quantity)
            self.assertEqual(line.owner_id, self.store.pk)

    def test_rows_of_other_warehouses_are_not_copied(self):
        other = make_warehouse(store=self.store, name="Other")
        self.stock(self.wh, 10)
        self.stock(other, 4)
        self.assertEqual(self.start().lines.count(), 1)

    def test_snapshot_keeps_the_last_movement(self):
        item = self.stock(self.wh, 10)
        make_movement(item)
        last = make_movement(item)
        line = self.start().lines.get()
        self.assertEqual(line.expected_last_movement_id, last.pk)

    def test_row_without_movements_has_no_last_movement(self):
        self.stock(self.wh, 10)
        self.assertIsNone(self.start().lines.get().expected_last_movement_id)

    def test_full_count_of_an_empty_warehouse_is_rejected(self):
        self.assert_error("lines", self.start)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_full_count_does_not_take_lines(self):
        self.stock(self.wh, 10)
        lines = [{"variant": self.variant, "owner": self.store}]
        self.assert_error("lines", self.start, lines=lines)

    def test_unknown_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.start("other")

    def test_note_is_cleaned(self):
        self.stock(self.wh, 10)
        self.assertEqual(self.start(note="  a   b ").note, "a b")

    def test_too_long_note_is_rejected(self):
        self.stock(self.wh, 10)
        self.assert_error("note", self.start, note="x" * 201)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_start_is_logged(self):
        self.stock(self.wh, 10)
        self.start()
        self.assertEqual(
            AuditLog.objects.filter(action=services.STARTED).count(), 1
        )


class StartPartialTests(StocktakeFlowBase):
    def lines_for(self, *variants, owner="store"):
        owner = self.store if owner == "store" else owner
        return [{"variant": variant, "owner": owner} for variant in variants]

    def test_partial_uses_system_stock_or_zero(self):
        second = self.extra_variant()
        self.stock(self.wh, 10)
        stocktake = self.start(
            "partial", lines=self.lines_for(self.variant, second)
        )
        self.assertEqual(self.line(stocktake).expected_quantity, Decimal("10"))
        missing = self.line(stocktake, second)
        self.assertEqual(missing.expected_quantity, Decimal("0"))
        self.assertIsNone(missing.expected_last_movement_id)

    def test_partial_counts_only_the_chosen_variants(self):
        second = self.extra_variant()
        self.stock(self.wh, 10)
        self.stock(self.wh, 3, second)
        stocktake = self.start("partial", lines=self.lines_for(self.variant))
        self.assertEqual(stocktake.lines.count(), 1)

    def test_platform_owner_in_a_seller_warehouse_is_rejected(self):
        lines = self.lines_for(self.variant, owner=None)
        self.assert_error("lines", self.start, "partial", lines=lines)

    def test_other_store_owner_in_a_seller_warehouse_is_rejected(self):
        _owner, other_store = make_store()
        lines = self.lines_for(self.variant, owner=other_store)
        self.assert_error("lines", self.start, "partial", lines=lines)

    def test_empty_lines_are_rejected(self):
        self.assert_error("lines", self.start, "partial", lines=[])
        self.assert_error("lines", self.start, "partial", lines=None)

    def test_too_many_lines_are_rejected(self):
        lines = self.lines_for(self.variant) * (rules.MAX_PARTIAL_LINES + 1)
        messages = self.assert_error("lines", self.start, "partial", lines=lines)
        self.assertIn(str(rules.MAX_PARTIAL_LINES), str(messages[0]))

    def test_duplicate_lines_are_rejected(self):
        lines = self.lines_for(self.variant, self.variant)
        self.assert_error("lines", self.start, "partial", lines=lines)

    def test_central_warehouse_can_count_one_variant_for_two_owners(self):
        lines = [
            {"variant": self.variant, "owner": self.store},
            {"variant": self.variant, "owner": None},
        ]
        stocktake = self.start("partial", warehouse=self.central, lines=lines)
        self.assertEqual(
            set(stocktake.lines.values_list("owner_id", flat=True)),
            {self.store.pk, None},
        )


class OpenStocktakeRuleTests(StocktakeFlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)

    def test_second_open_count_is_rejected(self):
        self.start()
        self.assert_error("warehouse_id", self.start)
        self.assertEqual(Stocktake.objects.count(), 1)

    def test_a_submitted_count_still_blocks(self):
        make_stocktake(self.wh, status=Status.SUBMITTED)
        self.assert_error("warehouse_id", self.start)

    def test_final_statuses_do_not_block(self):
        cases = [
            (Status.APPLIED, {}),
            (Status.CANCELLED, {}),
            (Status.REJECTED, {"rejection_reason": "abcde"}),
        ]
        for status, extra in cases:
            with self.subTest(status=status):
                warehouse = make_warehouse(store=self.store, name=f"W-{status}")
                self.stock(warehouse, 5)
                make_stocktake(warehouse, status=status, **extra)
                self.assertEqual(
                    self.start(warehouse=warehouse).status, Status.COUNTING
                )

    def test_another_warehouse_is_not_blocked(self):
        other = make_warehouse(store=self.store, name="Other")
        self.stock(other, 5)
        self.start()
        self.assertEqual(self.start(warehouse=other).status, Status.COUNTING)