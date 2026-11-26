from decimal import Decimal

from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import PriceKind
from apps.catalog.store_products.price_selectors import list_price_history

from .base import Status
from .price_base import PriceTestBase


class PriceHistorySelectorTests(PriceTestBase):
    def history(self, **kwargs):
        return list(list_price_history(self.store, self.store_product, **kwargs))

    def test_newest_row_comes_first(self):
        self.put("100")
        self.put("120")
        rows = self.history()
        self.assertEqual(
            [row.new_amount for row in rows], [Decimal("120"), Decimal("100")]
        )

    def test_filters_by_kind(self):
        self.put("100", kind=PriceKind.SALE)
        self.put("80", kind=PriceKind.PURCHASE)
        rows = self.history(kind=PriceKind.PURCHASE)
        self.assertEqual([row.kind for row in rows], [PriceKind.PURCHASE])

    def test_without_kind_returns_all_kinds(self):
        self.put("100", kind=PriceKind.SALE)
        self.put("80", kind=PriceKind.PURCHASE)
        self.assertEqual(len(self.history()), 2)

    def test_history_of_other_store_product_is_not_included(self):
        other = self.offer(self.blue)
        self.put("100", store_product=other)
        self.put("50")
        rows = self.history()
        self.assertEqual([row.new_amount for row in rows], [Decimal("50")])

    def test_store_product_of_other_store_is_not_found(self):
        _, variant = self.foreign(Status.APPROVED)
        theirs = self.offer(variant, store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            list_price_history(self.store, theirs)

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            list_price_history(self.store, self.store_product, kind="retail")