from decimal import Decimal

from apps.inventory.models import StockItem, Stocktake
from apps.inventory.stocktakes import services

from .flow_base import StocktakeFlowBase

STATUS = Stocktake.Status


class CountBase(StocktakeFlowBase):
    """One full stocktake with two lines: expected 10 and expected 4."""

    def setUp(self):
        super().setUp()
        self.item1 = self.stock(self.wh, 10)
        self.variant2 = self.extra_variant()
        self.item2 = self.stock(self.wh, 4, variant=self.variant2)
        self.take = self.start("full")
        self.line1 = self.line(self.take)
        self.line2 = self.line(self.take, self.variant2)
        self.assertEqual(self.take.lines.count(), 2)

    def fresh(self, line):
        line.refresh_from_db()
        return line

    def count_all(self):
        self.count(self.take, (self.line1, "10"), (self.line2, "4"))

    def submit(self):
        return services.submit_stocktake(actor=self.owner, stocktake=self.take)

    def submitted(self):
        self.count_all()
        return self.submit()

    def reject(self, reason="the count looks wrong"):
        return services.reject_stocktake(
            actor=self.admin, stocktake=self.take, reason=reason,
        )

    def cancel(self):
        return services.cancel_stocktake(actor=self.owner, stocktake=self.take)

    def error_of(self, field, func, **kwargs):
        return self.assert_error(
            field, func, actor=self.owner, stocktake=self.take, **kwargs
        )

    def assert_stock_untouched(self):
        self.assertEqual(StockItem.objects.get(pk=self.item1.pk).quantity, 10)
        self.assertEqual(StockItem.objects.get(pk=self.item2.pk).quantity, 4)
        self.assertEqual(self.moves(self.take), [])


class RecordCountsTests(CountBase):
    def test_writes_the_counted_quantity(self):
        self.count(self.take, (self.line1, "7"))
        self.assertEqual(self.fresh(self.line1).counted_quantity, Decimal("7"))
        self.assertIsNone(self.fresh(self.line2).counted_quantity)

    def test_zero_is_a_real_count(self):
        self.count(self.take, (self.line1, "0"))
        counted = self.fresh(self.line1).counted_quantity
        self.assertIsNotNone(counted)
        self.assertEqual(counted, Decimal("0"))

    def test_a_line_can_be_recounted(self):
        self.count(self.take, (self.line1, "7"))
        self.count(self.take, (self.line1, "9"))
        self.assertEqual(self.fresh(self.line1).counted_quantity, Decimal("9"))

    def test_several_lines_in_one_request(self):
        self.count(self.take, (self.line1, "7"), (self.line2, "3"))
        self.assertEqual(self.fresh(self.line1).counted_quantity, Decimal("7"))
        self.assertEqual(self.fresh(self.line2).counted_quantity, Decimal("3"))

    def test_returns_the_updated_lines(self):
        result = self.count(self.take, (self.line1, "7"), (self.line2, "3"))
        self.assertEqual(
            {line.pk for line in result}, {self.line1.pk, self.line2.pk}
        )

    def test_missing_note_key_keeps_the_old_note(self):
        self.count(self.take, (self.line1, "7", "first note"))
        self.count(self.take, (self.line1, "8"))
        line = self.fresh(self.line1)
        self.assertEqual(line.note, "first note")
        self.assertEqual(line.counted_quantity, Decimal("8"))

    def test_note_key_replaces_the_old_note(self):
        self.count(self.take, (self.line1, "7", "first note"))
        self.count(self.take, (self.line1, "8", "second note"))
        self.assertEqual(self.fresh(self.line1).note, "second note")

    def test_empty_request_is_rejected(self):
        self.error_of("lines", services.record_counts, counts=[])

    def test_duplicate_line_in_one_request_is_rejected(self):
        counts = [
            {"line_id": self.line1.pk, "counted_quantity": "7"},
            {"line_id": self.line1.pk, "counted_quantity": "8"},
        ]
        self.error_of("lines", services.record_counts, counts=counts)
        self.assertIsNone(self.fresh(self.line1).counted_quantity)

    def test_unknown_line_rejects_everything(self):
        counts = [
            {"line_id": self.line1.pk, "counted_quantity": "7"},
            {"line_id": 999999999, "counted_quantity": "1"},
        ]
        self.error_of("lines", services.record_counts, counts=counts)
        self.assertIsNone(self.fresh(self.line1).counted_quantity)

    def test_negative_quantity_rejects_everything(self):
        counts = [
            {"line_id": self.line1.pk, "counted_quantity": "7"},
            {"line_id": self.line2.pk, "counted_quantity": "-1"},
        ]
        self.error_of("lines", services.record_counts, counts=counts)
        self.assertIsNone(self.fresh(self.line1).counted_quantity)
        self.assertIsNone(self.fresh(self.line2).counted_quantity)

    def test_cannot_count_after_cancel(self):
        self.cancel()
        counts = [{"line_id": self.line1.pk, "counted_quantity": "1"}]
        self.error_of("status", services.record_counts, counts=counts)
        self.assertIsNone(self.fresh(self.line1).counted_quantity)


class SubmitTests(CountBase):
    def test_moves_to_submitted_and_records_who_and_when(self):
        self.count_all()
        result = self.submit()
        self.assertEqual(result.status, STATUS.SUBMITTED)
        fresh = self.reload(self.take)
        self.assertEqual(fresh.status, STATUS.SUBMITTED)
        self.assertEqual(fresh.submitted_by, self.owner)
        self.assertIsNotNone(fresh.submitted_at)

    def test_uncounted_line_blocks_submit(self):
        self.count(self.take, (self.line1, "10"))
        self.error_of("lines", services.submit_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.COUNTING)

    def test_difference_without_note_blocks_submit(self):
        self.count(self.take, (self.line1, "8"), (self.line2, "4"))
        self.error_of("lines", services.submit_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.COUNTING)

    def test_difference_with_short_note_blocks_submit(self):
        self.count(self.take, (self.line1, "8", "bad"), (self.line2, "4"))
        self.error_of("lines", services.submit_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.COUNTING)

    def test_difference_with_note_passes(self):
        self.count(
            self.take, (self.line1, "8", "two items broken"), (self.line2, "4"),
        )
        self.assertEqual(self.submit().status, STATUS.SUBMITTED)

    def test_zero_count_is_a_difference_and_needs_a_note(self):
        self.count(self.take, (self.line1, "0"), (self.line2, "4"))
        self.error_of("lines", services.submit_stocktake)
        self.count(self.take, (self.line1, "0", "the shelf was empty"))
        self.assertEqual(self.submit().status, STATUS.SUBMITTED)

    def test_cannot_submit_twice(self):
        self.submitted()
        self.error_of("status", services.submit_stocktake)

    def test_cannot_submit_a_cancelled_stocktake(self):
        self.count_all()
        self.cancel()
        self.error_of("status", services.submit_stocktake)

    def test_submit_changes_no_stock_and_writes_no_movement(self):
        self.count(
            self.take, (self.line1, "8", "two items broken"), (self.line2, "4"),
        )
        self.submit()
        self.assert_stock_untouched()


class RejectTests(CountBase):
    def test_records_who_when_and_why(self):
        self.submitted()
        result = self.reject("the count looks wrong")
        self.assertEqual(result.status, STATUS.REJECTED)
        fresh = self.reload(self.take)
        self.assertEqual(fresh.status, STATUS.REJECTED)
        self.assertEqual(fresh.rejected_by, self.admin)
        self.assertIsNotNone(fresh.rejected_at)
        self.assertEqual(fresh.rejection_reason, "the count looks wrong")

    def test_short_reason_is_rejected(self):
        self.submitted()
        self.error_of("reason", services.reject_stocktake, reason="abc")
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)

    def test_empty_reason_is_rejected(self):
        self.submitted()
        self.error_of("reason", services.reject_stocktake, reason="")
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)

    def test_cannot_reject_while_counting(self):
        self.error_of(
            "status", services.reject_stocktake, reason="the count looks wrong",
        )
        self.assertEqual(self.reload(self.take).status, STATUS.COUNTING)

    def test_cannot_reject_twice(self):
        self.submitted()
        self.reject()
        self.error_of(
            "status", services.reject_stocktake, reason="the count looks wrong",
        )

    def test_rejected_stocktake_cannot_be_recounted(self):
        self.submitted()
        self.reject()
        counts = [{"line_id": self.line1.pk, "counted_quantity": "1"}]
        self.error_of("status", services.record_counts, counts=counts)

    def test_a_new_stocktake_can_start_after_reject(self):
        self.submitted()
        self.reject()
        again = self.start("full")
        self.assertNotEqual(again.pk, self.take.pk)
        self.assertEqual(again.status, STATUS.COUNTING)

    def test_reject_changes_no_stock_and_writes_no_movement(self):
        self.submitted()
        self.reject()
        self.assert_stock_untouched()


class CancelTests(CountBase):
    def test_cancel_while_counting(self):
        result = self.cancel()
        self.assertEqual(result.status, STATUS.CANCELLED)
        fresh = self.reload(self.take)
        self.assertEqual(fresh.status, STATUS.CANCELLED)
        self.assertEqual(fresh.cancelled_by, self.owner)
        self.assertIsNotNone(fresh.cancelled_at)

    def test_cancel_after_submit(self):
        self.submitted()
        self.assertEqual(self.cancel().status, STATUS.CANCELLED)

    def test_cannot_cancel_twice(self):
        self.cancel()
        self.error_of("status", services.cancel_stocktake)

    def test_cannot_cancel_a_rejected_stocktake(self):
        self.submitted()
        self.reject()
        self.error_of("status", services.cancel_stocktake)

    def test_a_new_stocktake_can_start_after_cancel(self):
        self.cancel()
        again = self.start("full")
        self.assertNotEqual(again.pk, self.take.pk)
        self.assertEqual(again.status, STATUS.COUNTING)

    def test_cancel_changes_no_stock_and_writes_no_movement(self):
        self.submitted()
        self.cancel()
        self.assert_stock_untouched()