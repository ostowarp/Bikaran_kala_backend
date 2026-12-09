from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.models import (
    StockMovement,
    StockPlacement,
    WarehouseLocation,
)
from apps.inventory.stock import services
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.warehouses.base import make_warehouse

OUT = services.KIND_TRANSFER_OUT
IN = services.KIND_TRANSFER_IN


def put(stock, location, quantity):
    return StockPlacement.objects.create(
        stock_item=stock, location=location, quantity=quantity
    )


class TakeBase(TestCase):
    """Stock of 10: A-1 holds 7, B-1 holds 2 and 1 has no place."""

    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()
        make_store_product(cls.store, cls.variant, cls.owner)
        cls.stock = make_stock_item(
            cls.wh, cls.variant, owner=cls.store, quantity=10
        )
        cls.a = make_location(cls.wh, "A-1")
        cls.b = make_location(cls.wh, "B-1")
        cls.c = make_location(cls.wh, "C-1")
        put(cls.stock, cls.a, 7)
        put(cls.stock, cls.b, 2)

    def setUp(self):
        self.moves = self.count_moves()

    def count_moves(self):
        return StockMovement.objects.filter(stock_item=self.stock).count()

    def move(self, change, **extra):
        options = {"kind": OUT, "from_locations": True}
        options.update(extra)
        return services.apply_movement(
            actor=self.owner, warehouse=self.wh, variant=self.variant,
            owner=self.store, change=Decimal(change), **options,
        )

    def qty(self, location):
        row = StockPlacement.objects.filter(
            stock_item=self.stock, location=location
        ).first()
        return row.quantity if row else None

    def stored(self, movement):
        return StockMovement.objects.get(pk=movement.pk).placement_sources

    def source(self, location, quantity):
        return {
            "location_id": location.pk,
            "code": location.code,
            "quantity": quantity,
        }

    def stock_quantity(self):
        self.stock.refresh_from_db()
        return self.stock.quantity

    def assert_untouched(self):
        self.assertEqual(self.stock_quantity(), 10)
        self.assertEqual(self.qty(self.a), 7)
        self.assertEqual(self.qty(self.b), 2)
        self.assertEqual(self.count_moves(), self.moves)


class TakeFromLocationsTests(TakeBase):
    def test_unplaced_units_go_first(self):
        movement = self.move(-1)
        self.assertEqual(
            self.stored(movement), {"unplaced": "1.000", "locations": []}
        )
        self.assertEqual(self.qty(self.a), 7)
        self.assertEqual(self.qty(self.b), 2)
        self.assertEqual(self.stock_quantity(), 9)

    def test_then_the_place_with_fewest_units(self):
        movement = self.move(-5)
        self.assertEqual(
            self.stored(movement),
            {
                "unplaced": "1.000",
                "locations": [
                    self.source(self.b, "2.000"),
                    self.source(self.a, "2.000"),
                ],
            },
        )
        self.assertIsNone(self.qty(self.b))
        self.assertEqual(self.qty(self.a), 5)
        self.assertEqual(self.stock_quantity(), 5)

    def test_tie_goes_to_the_smaller_code(self):
        first = make_location(self.wh, "A-0")
        StockPlacement.objects.filter(
            stock_item=self.stock, location=self.a
        ).update(quantity=3)
        StockPlacement.objects.filter(
            stock_item=self.stock, location=self.b
        ).update(quantity=4)
        put(self.stock, first, 3)
        movement = self.move(-1)
        self.assertEqual(
            self.stored(movement),
            {
                "unplaced": "0.000",
                "locations": [self.source(first, "1.000")],
            },
        )
        self.assertEqual(self.qty(first), 2)
        self.assertEqual(self.qty(self.a), 3)

    def test_whole_quantity_empties_everything(self):
        movement = self.move(-10)
        self.assertEqual(
            self.stored(movement),
            {
                "unplaced": "1.000",
                "locations": [
                    self.source(self.b, "2.000"),
                    self.source(self.a, "7.000"),
                ],
            },
        )
        self.assertFalse(
            StockPlacement.objects.filter(stock_item=self.stock).exists()
        )
        self.assertEqual(self.stock_quantity(), 0)

    def test_inactive_place_is_taken_too(self):
        WarehouseLocation.objects.filter(pk=self.b.pk).update(
            is_active=False
        )
        movement = self.move(-3)
        self.assertEqual(
            self.stored(movement),
            {
                "unplaced": "1.000",
                "locations": [self.source(self.b, "2.000")],
            },
        )
        self.assertIsNone(self.qty(self.b))

    def test_location_takes_all_from_it(self):
        movement = self.move(-5, location=self.a)
        self.assertEqual(
            self.stored(movement),
            {
                "unplaced": "0.000",
                "locations": [self.source(self.a, "5.000")],
            },
        )
        self.assertEqual(self.qty(self.a), 2)
        self.assertEqual(self.qty(self.b), 2)
        self.assertEqual(self.stock_quantity(), 5)

    def test_short_location_is_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            self.move(-5, location=self.b)
        self.assertIn("location", caught.exception.detail)
        self.assert_untouched()

    def test_location_without_units_is_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            self.move(-1, location=self.c)
        self.assertIn("location", caught.exception.detail)
        self.assert_untouched()

    def test_plain_decrease_keeps_empty_sources(self):
        movement = self.move(-1, from_locations=False)
        self.assertEqual(self.stored(movement), {})

    def test_increase_is_plain(self):
        movement = self.move(2, kind=IN)
        self.assertEqual(self.stored(movement), {})
        self.assertEqual(self.stock_quantity(), 12)


class TakeOptionsTests(TakeBase):
    def test_location_needs_the_flag(self):
        with self.assertRaises(ValueError):
            self.move(-1, from_locations=False, location=self.a)

    def test_location_needs_a_decrease(self):
        with self.assertRaises(ValueError):
            self.move(2, kind=IN, location=self.a)

    def test_default_stays_strict(self):
        with self.assertRaises(ValidationError) as caught:
            self.move(-2, from_locations=False)
        self.assertIn("change", caught.exception.detail)
        self.assert_untouched()


class TakeAuditTests(TakeBase):
    def logs(self):
        return AuditLog.objects.filter(action=services.TRANSFER_OUT)

    def test_log_keeps_where_it_came_from(self):
        movement = self.move(-5)
        log = self.logs().get()
        self.assertEqual(
            log.metadata["placement_sources"], self.stored(movement)
        )

    def test_plain_decrease_logs_no_sources(self):
        self.move(-1, from_locations=False)
        self.assertNotIn(
            "placement_sources", self.logs().get().metadata
        )

    def test_rejected_take_writes_no_log(self):
        with self.assertRaises(ValidationError):
            self.move(-5, location=self.b)
        self.assertFalse(self.logs().exists())