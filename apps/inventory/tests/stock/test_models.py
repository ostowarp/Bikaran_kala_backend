from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.inventory.models import StockItem, StockMovement, StockMovementQuerySet
from apps.inventory.stock.rules import MAX_QUANTITY
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_movement, make_stock_item, make_stock_variant

Kind = StockMovement.Kind


class StockItemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.central = make_warehouse(name="Central")
        cls.own = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()

    def assert_db_rejects(self, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_stock_item(**kwargs)

    def test_quantity_defaults_to_zero(self):
        item = make_stock_item(self.own, self.variant, owner=self.store)
        self.assertEqual(item.quantity, Decimal("0"))

    def test_negative_quantity_is_rejected(self):
        self.assert_db_rejects(
            warehouse=self.own, variant=self.variant, owner=self.store, quantity=-1
        )

    def test_same_owned_row_twice_is_rejected(self):
        make_stock_item(self.own, self.variant, owner=self.store)
        self.assert_db_rejects(
            warehouse=self.own, variant=self.variant, owner=self.store
        )

    def test_same_platform_row_twice_is_rejected(self):
        make_stock_item(self.central, self.variant)
        self.assert_db_rejects(warehouse=self.central, variant=self.variant)

    def test_platform_and_seller_can_share_a_central_warehouse(self):
        make_stock_item(self.central, self.variant)
        make_stock_item(self.central, self.variant, owner=self.store)
        self.assertEqual(StockItem.objects.count(), 2)

    def test_two_sellers_can_share_a_central_warehouse(self):
        _, other = make_store()
        make_stock_item(self.central, self.variant, owner=self.store)
        make_stock_item(self.central, self.variant, owner=other)
        self.assertEqual(StockItem.objects.count(), 2)

    def test_same_variant_in_several_warehouses(self):
        second = make_warehouse(store=self.store, name="Second")
        make_stock_item(self.own, self.variant, owner=self.store)
        make_stock_item(second, self.variant, owner=self.store)
        make_stock_item(self.central, self.variant, owner=self.store)
        self.assertEqual(StockItem.objects.count(), 3)

    def test_max_quantity_fits_the_column(self):
        item = make_stock_item(
            self.own, self.variant, owner=self.store, quantity=MAX_QUANTITY
        )
        item.refresh_from_db()
        self.assertEqual(item.quantity, MAX_QUANTITY)

    def test_max_quantity_matches_field_size(self):
        field = StockItem._meta.get_field("quantity")
        digits = field.max_digits - field.decimal_places
        limit = Decimal("9" * digits + "." + "9" * field.decimal_places)
        self.assertEqual(limit, MAX_QUANTITY)

    def test_warehouse_with_stock_cannot_be_deleted(self):
        make_stock_item(self.own, self.variant, owner=self.store)
        with self.assertRaises(ProtectedError):
            self.own.delete()


class StockMovementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.warehouse = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()
        cls.item = make_stock_item(cls.warehouse, cls.variant, owner=cls.store)

    def assert_db_rejects(self, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_movement(self.item, **kwargs)

    def test_kinds_are_the_agreed_ten(self):
        self.assertEqual(
            set(Kind.values),
            {
                "opening",
                "adjustment",
                "platform_adjustment",
                "transfer_in",
                "transfer_out",
                "count_in",
                "count_out",
                "purchase_in",
                "sale_out",
                "sale_return",
            },
        )

    def test_zero_change_is_rejected(self):
        self.assert_db_rejects(change="0")

    def test_negative_quantity_after_is_rejected(self):
        self.assert_db_rejects(change="-1", quantity_after=Decimal("-1"))

    def test_sign_must_fit_the_kind(self):
        bad = [
            (Kind.OPENING, "-1"),
            (Kind.TRANSFER_IN, "-1"),
            (Kind.TRANSFER_OUT, "1"),
            (Kind.COUNT_IN, "-1"),
            (Kind.COUNT_OUT, "1"),
        ]
        for kind, change in bad:
            with self.subTest(kind=kind, change=change):
                self.assert_db_rejects(kind=kind, change=change)

    def test_valid_signs_are_accepted(self):
        good = [
            (Kind.OPENING, "1"),
            (Kind.TRANSFER_IN, "1"),
            (Kind.TRANSFER_OUT, "-1"),
            (Kind.COUNT_IN, "1"),
            (Kind.COUNT_OUT, "-1"),
            (Kind.ADJUSTMENT, "1"),
            (Kind.ADJUSTMENT, "-1"),
            (Kind.PLATFORM_ADJUSTMENT, "1"),
            (Kind.PLATFORM_ADJUSTMENT, "-1"),
        ]
        for kind, change in good:
            with self.subTest(kind=kind, change=change):
                make_movement(self.item, kind=kind, change=change)
        self.assertEqual(StockMovement.objects.count(), len(good))

    def test_reason_is_optional(self):
        movement = make_movement(self.item)
        self.assertEqual(movement.reason, "")

    def test_saving_an_existing_row_is_blocked(self):
        movement = make_movement(self.item)
        movement.reason = "changed"
        with self.assertRaises(RuntimeError):
            movement.save()

    def test_deleting_a_row_is_blocked(self):
        movement = make_movement(self.item)
        with self.assertRaises(RuntimeError):
            movement.delete()

    def test_bulk_update_is_blocked(self):
        movement = make_movement(self.item)
        with self.assertRaises(RuntimeError):
            StockMovement.objects.filter(pk=movement.pk).update(reason="changed")

    def test_bulk_update_method_is_blocked(self):
        movement = make_movement(self.item)
        movement.reason = "changed"
        with self.assertRaises(RuntimeError):
            StockMovement.objects.bulk_update([movement], ["reason"])

    def test_bulk_delete_is_blocked(self):
        make_movement(self.item)
        with self.assertRaises(RuntimeError):
            StockMovement.objects.all().delete()
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_manager_uses_the_blocking_queryset(self):
        self.assertIsInstance(StockMovement.objects.all(), StockMovementQuerySet)

    def test_bulk_create_is_allowed(self):
        actor = make_user()
        StockMovement.objects.bulk_create(
            [
                StockMovement(
                    stock_item=self.item,
                    kind=Kind.OPENING,
                    change=Decimal("3"),
                    quantity_after=Decimal("3"),
                    actor=actor,
                )
            ]
        )
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_newest_movement_comes_first(self):
        first = make_movement(self.item)
        second = make_movement(self.item)
        self.assertEqual(list(StockMovement.objects.all()), [second, first])

    def test_stock_item_with_movements_cannot_be_deleted(self):
        make_movement(self.item)
        with self.assertRaises(ProtectedError):
            self.item.delete()

    def test_actor_with_movements_cannot_be_deleted(self):
        actor = make_user()
        make_movement(self.item, actor=actor)
        with self.assertRaises(ProtectedError):
            actor.delete()