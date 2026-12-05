from decimal import Decimal
from unittest.mock import patch

from rest_framework.exceptions import ValidationError

from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement, Stocktake
from apps.inventory.stock import services as stock_services
from apps.inventory.stocktakes import services

from .flow_base import StocktakeFlowBase

STATUS = Stocktake.Status


class ApplyBase(StocktakeFlowBase):
    """One full stocktake over three items: X expects 10, Y expects 4, Z expects 6."""

    def setUp(self):
        super().setUp()
        self.vx = self.variant
        self.vy = self.extra_variant()
        self.vz = self.extra_variant()
        self.ix = self.stock(self.wh, 10, variant=self.vx)
        self.iy = self.stock(self.wh, 4, variant=self.vy)
        self.iz = self.stock(self.wh, 6, variant=self.vz)
        self.take = self.start("full")
        self.lx = self.line(self.take, self.vx)
        self.ly = self.line(self.take, self.vy)
        self.lz = self.line(self.take, self.vz)

    def quantity(self, item):
        return StockItem.objects.get(pk=item.pk).quantity

    def move_stock(self, change, variant=None):
        """A normal ledger movement made by someone else after the snapshot."""
        stock_services.apply_movement(
            actor=self.owner, warehouse=self.wh,
            variant=variant or self.variant, owner=self.store,
            kind=StockMovement.Kind.ADJUSTMENT, change=Decimal(change),
            reason="manual fix",
        )

    def count_all(self, x="8", y="7", z="6"):
        self.count(
            self.take,
            (self.lx, x, "two were broken"),
            (self.ly, y, "found three more"),
            (self.lz, z),
        )

    def ready(self, **counts):
        self.count_all(**counts)
        return services.submit_stocktake(actor=self.owner, stocktake=self.take)

    def apply(self, actor=None):
        return services.apply_stocktake(
            actor=actor or self.owner, stocktake=self.take,
        )

    def reject(self):
        return services.reject_stocktake(
            actor=self.admin, stocktake=self.take, reason="the count looks wrong",
        )

    def cancel(self):
        return services.cancel_stocktake(actor=self.owner, stocktake=self.take)

    def error_of(self, field, func, **kwargs):
        return self.assert_error(
            field, func, actor=self.owner, stocktake=self.take, **kwargs
        )

    def by_item(self):
        return {move.stock_item_id: move for move in self.moves(self.take)}


class ApplyTests(ApplyBase):
    def test_example_x_y_z(self):
        self.ready()
        self.apply()
        self.assertEqual(self.quantity(self.ix), Decimal("8"))
        self.assertEqual(self.quantity(self.iy), Decimal("7"))
        self.assertEqual(self.quantity(self.iz), Decimal("6"))
        moves = self.by_item()
        self.assertEqual(len(moves), 2)
        self.assertEqual(moves[self.ix.pk].kind, StockMovement.Kind.COUNT_OUT)
        self.assertEqual(moves[self.ix.pk].change, Decimal("-2"))
        self.assertEqual(moves[self.iy.pk].kind, StockMovement.Kind.COUNT_IN)
        self.assertEqual(moves[self.iy.pk].change, Decimal("3"))
        self.assertNotIn(self.iz.pk, moves)

    def test_marks_applied_and_records_who_and_when(self):
        self.ready()
        result = self.apply(actor=self.admin)
        self.assertEqual(result.status, STATUS.APPLIED)
        fresh = self.reload(self.take)
        self.assertEqual(fresh.status, STATUS.APPLIED)
        self.assertEqual(fresh.applied_by, self.admin)
        self.assertIsNotNone(fresh.applied_at)

    def test_movement_points_back_to_the_stocktake(self):
        self.ready()
        self.apply()
        move = self.by_item()[self.ix.pk]
        self.assertEqual(move.reference_type, "inventory.stocktake")
        self.assertEqual(move.reference_id, str(self.take.pk))
        self.assertEqual(move.actor_id, self.owner.pk)
        self.assertEqual(move.reason, "two were broken")
        self.assertEqual(move.quantity_after, Decimal("8"))

    def test_all_lines_matching_makes_no_movement(self):
        self.ready(x="10", y="4", z="6")
        result = self.apply()
        self.assertEqual(result.status, STATUS.APPLIED)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("10"))
        self.assertEqual(self.quantity(self.iy), Decimal("4"))
        self.assertEqual(self.quantity(self.iz), Decimal("6"))

    def test_zero_count_empties_the_item(self):
        self.count(
            self.take,
            (self.lx, "0", "the shelf was empty"),
            (self.ly, "4"),
            (self.lz, "6"),
        )
        services.submit_stocktake(actor=self.owner, stocktake=self.take)
        self.apply()
        self.assertEqual(self.quantity(self.ix), Decimal("0"))
        move = self.by_item()[self.ix.pk]
        self.assertEqual(move.kind, StockMovement.Kind.COUNT_OUT)
        self.assertEqual(move.change, Decimal("-10"))

    def test_cannot_apply_while_counting(self):
        self.count_all()
        self.error_of("status", services.apply_stocktake)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("10"))

    def test_cannot_apply_twice(self):
        self.ready()
        self.apply()
        self.error_of("status", services.apply_stocktake)
        self.assertEqual(len(self.moves(self.take)), 2)
        self.assertEqual(self.quantity(self.ix), Decimal("8"))

    def test_cannot_apply_a_cancelled_stocktake(self):
        self.ready()
        self.cancel()
        self.error_of("status", services.apply_stocktake)
        self.assertEqual(self.moves(self.take), [])

    def test_cannot_apply_a_rejected_stocktake(self):
        self.ready()
        self.reject()
        self.error_of("status", services.apply_stocktake)
        self.assertEqual(self.moves(self.take), [])

    def test_changed_quantity_after_start_blocks_apply(self):
        self.ready()
        self.move_stock("-1")
        self.error_of("lines", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("9"))

    def test_changed_last_movement_blocks_even_if_quantity_is_back(self):
        self.ready()
        self.move_stock("1")
        self.move_stock("-1")
        self.assertEqual(self.quantity(self.ix), Decimal("10"))
        self.error_of("lines", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])

    def test_one_stale_line_blocks_every_line(self):
        self.ready()
        self.move_stock("1", variant=self.vz)
        self.error_of("lines", services.apply_stocktake)
        self.assertEqual(self.quantity(self.ix), Decimal("10"))
        self.assertEqual(self.quantity(self.iy), Decimal("4"))
        self.assertEqual(self.moves(self.take), [])

    def test_cancel_and_recount_is_the_way_out_of_stale(self):
        self.ready()
        self.move_stock("-1")
        self.error_of("lines", services.apply_stocktake)
        self.cancel()
        again = self.start("full")
        lx = self.line(again, self.vx)
        ly = self.line(again, self.vy)
        lz = self.line(again, self.vz)
        self.assertEqual(lx.expected_quantity, Decimal("9"))
        self.count(again, (lx, "9"), (ly, "4"), (lz, "6"))
        services.submit_stocktake(actor=self.owner, stocktake=again)
        services.apply_stocktake(actor=self.owner, stocktake=again)
        self.assertEqual(self.reload(again).status, STATUS.APPLIED)
        self.assertEqual(self.quantity(self.ix), Decimal("9"))

    def test_item_created_after_start_is_left_alone(self):
        extra = self.extra_variant()
        item = self.stock(self.wh, 5, variant=extra)
        self.ready()
        self.apply()
        self.assertEqual(self.reload(self.take).status, STATUS.APPLIED)
        self.assertEqual(self.quantity(item), Decimal("5"))
        self.assertNotIn(item.pk, self.by_item())

    def test_a_failing_movement_undoes_the_whole_apply(self):
        self.ready()
        real = stock_services.apply_movement
        done = []

        def flaky(**kwargs):
            if done:
                raise ValidationError({"lines": ["forced failure"]})
            done.append(kwargs["variant"].pk)
            return real(**kwargs)

        with patch.object(stock_services, "apply_movement", flaky):
            self.error_of("lines", services.apply_stocktake)
        self.assertEqual(len(done), 1)
        self.assertEqual(self.quantity(self.ix), Decimal("10"))
        self.assertEqual(self.quantity(self.iy), Decimal("4"))
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)


class ApplyLogTests(ApplyBase):
    def actions(self):
        return list(
            AuditLog.objects.filter(action__startswith="stocktake.")
            .order_by("id").values_list("action", flat=True)
        )

    def test_full_flow_logs_each_step_once(self):
        self.ready()
        self.apply()
        self.assertEqual(
            self.actions(),
            [
                "stocktake.started", "stocktake.counted",
                "stocktake.submitted", "stocktake.applied",
            ],
        )

    def test_reject_is_logged(self):
        self.ready()
        self.reject()
        self.assertEqual(self.actions()[-1], "stocktake.rejected")

    def test_cancel_is_logged(self):
        self.cancel()
        self.assertEqual(self.actions()[-1], "stocktake.cancelled")

    def test_applied_log_has_the_details(self):
        self.ready()
        self.apply()
        log = AuditLog.objects.get(action="stocktake.applied")
        self.assertEqual(log.target_type, "inventory.stocktake")
        self.assertEqual(str(log.target_id), str(self.take.pk))
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.actor_id, self.owner.pk)
        meta = log.metadata
        self.assertEqual(meta["stocktake_id"], self.take.pk)
        self.assertEqual(meta["kind"], "full")
        self.assertEqual(meta["warehouse_id"], self.wh.pk)
        self.assertEqual(meta["line_count"], 3)
        self.assertEqual(meta["movement_count"], 2)
        changes = {item["variant_id"]: item for item in meta["changes"]}
        self.assertEqual(set(changes), {self.vx.pk, self.vy.pk})
        entry = changes[self.vx.pk]
        self.assertEqual(entry["line_id"], self.lx.pk)
        self.assertEqual(entry["owner_store_id"], self.store.pk)
        self.assertEqual(Decimal(entry["expected"]), Decimal("10"))
        self.assertEqual(Decimal(entry["counted"]), Decimal("8"))

    def test_each_movement_gets_its_own_stock_log(self):
        self.ready()
        self.apply()
        self.assertEqual(
            AuditLog.objects.filter(action="stock.count_out").count(), 1
        )
        self.assertEqual(
            AuditLog.objects.filter(action="stock.count_in").count(), 1
        )

    def test_failed_apply_logs_nothing(self):
        self.ready()
        self.move_stock("-1")
        self.error_of("lines", services.apply_stocktake)
        self.assertNotIn("stocktake.applied", self.actions())
        self.assertFalse(
            AuditLog.objects.filter(action__startswith="stock.count_").exists()
        )