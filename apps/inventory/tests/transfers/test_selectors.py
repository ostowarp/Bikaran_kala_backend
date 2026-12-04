from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.tests.stock.base import make_stock_variant
from apps.inventory.tests.transfers.base import (
    KIND, STATUS, make_transfer, make_transfer_line,
)
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import selectors


class TransferSelectorBase(TestCase):
    def setUp(self):
        self.user, self.store = make_store()
        self.other_user, self.other = make_store()
        self.wh = make_warehouse(self.store, "S1")
        self.wh2 = make_warehouse(self.store, "S2")
        self.other_wh = make_warehouse(self.other, "O1")
        self.central = make_warehouse(None, "C1")
        self.central2 = make_warehouse(None, "C2")
        self.variant = make_stock_variant()

        self.mine = make_transfer(self.wh, self.central, self.user, self.store)
        self.mine_internal = make_transfer(
            self.wh, self.wh2, self.user, self.store,
            kind=KIND.SELLER_INTERNAL, status=STATUS.RECEIVED,
        )
        self.theirs = make_transfer(
            self.other_wh, self.central, self.other_user, self.other
        )
        self.platform_own = make_transfer(
            self.central, self.central2, self.user, None,
            kind=KIND.PLATFORM_INTERNAL, status=STATUS.RECEIVED,
        )


class StoreListTests(TransferSelectorBase):
    def test_only_own_and_newest_first(self):
        result = list(selectors.list_store_transfers(self.store))
        self.assertEqual(result, [self.mine_internal, self.mine])

    def test_filter_by_status(self):
        result = list(
            selectors.list_store_transfers(self.store, status="received")
        )
        self.assertEqual(result, [self.mine_internal])

    def test_filter_by_kind(self):
        result = list(
            selectors.list_store_transfers(
                self.store, kind="seller_to_platform"
            )
        )
        self.assertEqual(result, [self.mine])

    def test_filter_by_warehouse_matches_source_or_destination(self):
        by_central = selectors.list_store_transfers(
            self.store, warehouse_id=self.central.pk
        )
        self.assertEqual(list(by_central), [self.mine])
        by_source = selectors.list_store_transfers(
            self.store, warehouse_id=self.wh.pk
        )
        self.assertEqual(list(by_source), [self.mine_internal, self.mine])

    def test_store_without_transfers_is_empty(self):
        _, third = make_store()
        self.assertEqual(list(selectors.list_store_transfers(third)), [])


class AllListTests(TransferSelectorBase):
    def test_all_returns_everything(self):
        result = set(selectors.list_all_transfers())
        self.assertEqual(
            result,
            {self.mine, self.mine_internal, self.theirs, self.platform_own},
        )

    def test_platform_only_has_no_owner(self):
        result = list(selectors.list_all_transfers(platform=True))
        self.assertEqual(result, [self.platform_own])

    def test_by_store(self):
        result = list(selectors.list_all_transfers(store=self.other))
        self.assertEqual(result, [self.theirs])

    def test_store_and_platform_together_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            selectors.list_all_transfers(store=self.store, platform=True)

    def test_filters_combine(self):
        result = set(selectors.list_all_transfers(status="requested"))
        self.assertEqual(result, {self.mine, self.theirs})


class GetTests(TransferSelectorBase):
    def test_get_store_transfer_own(self):
        found = selectors.get_store_transfer(self.store, self.mine.pk)
        self.assertEqual(found, self.mine)

    def test_get_store_transfer_of_another_owner_is_none(self):
        self.assertIsNone(
            selectors.get_store_transfer(self.store, self.theirs.pk)
        )
        self.assertIsNone(selectors.get_store_transfer(self.store, 999999))

    def test_get_transfer_any_owner(self):
        self.assertEqual(selectors.get_transfer(self.theirs.pk), self.theirs)
        self.assertIsNone(selectors.get_transfer(999999))

    def test_lines_and_variants_are_prefetched(self):
        make_transfer_line(self.mine, self.variant)
        transfer = selectors.get_transfer(self.mine.pk)
        with self.assertNumQueries(0):
            lines = list(transfer.lines.all())
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0].variant.product.pk, self.variant.product_id)