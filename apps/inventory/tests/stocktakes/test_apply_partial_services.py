from decimal import Decimal

from apps.inventory.models import Stocktake, Warehouse
from apps.inventory.stocktakes import services

from .test_apply_services import ApplyBase

STATUS = Stocktake.Status


class PartialApplyTests(ApplyBase):
    """A partial count over X and Y only; Z is not part of it."""

    def setUp(self):
        super().setUp()
        self.cancel()
        self.take = self.start("partial", lines=[
            {"variant": self.vx, "owner": self.store},
            {"variant": self.vy, "owner": self.store},
        ])
        self.lx = self.line(self.take, self.vx)
        self.ly = self.line(self.take, self.vy)

    def ready_partial(self, x="8", y="7"):
        self.count(
            self.take,
            (self.lx, x, "two were broken"),
            (self.ly, y, "found three more"),
        )
        return services.submit_stocktake(actor=self.owner, stocktake=self.take)

    def test_has_only_the_chosen_lines(self):
        self.assertEqual(self.take.lines.count(), 2)

    def test_only_chosen_items_change(self):
        self.ready_partial()
        self.apply()
        self.assertEqual(self.quantity(self.ix), Decimal("8"))
        self.assertEqual(self.quantity(self.iy), Decimal("7"))
        self.assertEqual(self.quantity(self.iz), Decimal("6"))
        self.assertEqual(len(self.moves(self.take)), 2)

    def test_movement_of_an_unchosen_item_does_not_block(self):
        self.ready_partial()
        self.move_stock("5", variant=self.vz)
        result = self.apply()
        self.assertEqual(result.status, STATUS.APPLIED)
        self.assertEqual(self.quantity(self.iz), Decimal("11"))

    def test_movement_of_a_chosen_item_blocks(self):
        self.ready_partial()
        self.move_stock("1", variant=self.vy)
        self.error_of("lines", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("10"))


class InactiveTests(ApplyBase):
    """Increases need an active warehouse and variant; decreases do not."""

    def deactivate_warehouse(self):
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)

    def deactivate_variant(self, variant):
        type(variant).objects.filter(pk=variant.pk).update(is_active=False)

    def test_increase_in_an_inactive_warehouse_is_refused(self):
        self.ready()
        self.deactivate_warehouse()
        self.error_of("warehouse_id", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("10"))
        self.assertEqual(self.quantity(self.iy), Decimal("4"))

    def test_decrease_in_an_inactive_warehouse_is_allowed(self):
        self.ready(x="8", y="4", z="6")
        self.deactivate_warehouse()
        result = self.apply()
        self.assertEqual(result.status, STATUS.APPLIED)
        self.assertEqual(self.quantity(self.ix), Decimal("8"))

    def test_increase_of_an_inactive_variant_is_refused(self):
        self.ready()
        self.deactivate_variant(self.vy)
        self.error_of("variant_id", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])
        self.assertEqual(self.quantity(self.ix), Decimal("10"))

    def test_decrease_of_an_inactive_variant_is_allowed(self):
        self.ready(x="8", y="4", z="6")
        self.deactivate_variant(self.vx)
        result = self.apply()
        self.assertEqual(result.status, STATUS.APPLIED)
        self.assertEqual(self.quantity(self.ix), Decimal("8"))


class MissingItemTests(ApplyBase):
    """A chosen line may have no stock row yet: it expects 0."""

    def setUp(self):
        super().setUp()
        self.cancel()
        self.new = self.extra_variant()
        self.take = self.start("partial", lines=[
            {"variant": self.new, "owner": self.store},
        ])
        self.ln = self.line(self.take, self.new)

    def submit(self):
        return services.submit_stocktake(actor=self.owner, stocktake=self.take)

    def test_line_expects_zero(self):
        self.assertEqual(self.ln.expected_quantity, Decimal("0"))
        self.assertIsNone(self.ln.expected_last_movement_id)

    def test_counting_more_than_zero_creates_the_stock_row(self):
        self.count(self.take, (self.ln, "3", "found on the shelf"))
        self.submit()
        self.apply()
        moves = self.moves(self.take)
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0].kind, "count_in")
        self.assertEqual(moves[0].change, Decimal("3"))
        item = moves[0].stock_item
        self.assertEqual(item.quantity, Decimal("3"))
        self.assertEqual(item.warehouse_id, self.wh.pk)
        self.assertEqual(item.owner_id, self.store.pk)

    def test_counting_zero_makes_no_row_and_no_movement(self):
        self.count(self.take, (self.ln, "0"))
        self.submit()
        self.apply()
        self.assertEqual(self.moves(self.take), [])
        self.assertFalse(type(self.ix).objects.filter(variant=self.new).exists())

    def test_row_created_after_start_blocks_apply(self):
        self.count(self.take, (self.ln, "3", "found on the shelf"))
        self.submit()
        self.move_stock("2", variant=self.new)
        self.error_of("lines", services.apply_stocktake)
        self.assertEqual(self.reload(self.take).status, STATUS.SUBMITTED)
        self.assertEqual(self.moves(self.take), [])