from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.access.factories import make_store
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import StoreCategory
from apps.discounts.models import Discount
from apps.discounts.store_discounts.selectors import (
    current_filter,
    get_store_discount,
    is_current,
    list_store_discounts,
)

from .base import DiscountTestBase


class SelectorTestBase(DiscountTestBase):
    def states(self):
        """پنج تخفیف: دو تا الان در حال اعمال و سه تا نه."""
        now = timezone.now()
        day = timedelta(days=1)
        return {
            "current": self.discount(),
            "windowed": self.discount(starts_at=now - day, ends_at=now + day),
            "inactive": self.discount(is_active=False),
            "scheduled": self.discount(starts_at=now + day),
            "expired": self.discount(ends_at=now - day),
        }


class ListDiscountsTests(SelectorTestBase):
    def ids(self, **kwargs):
        return set(
            list_store_discounts(self.store, **kwargs).values_list("pk", flat=True)
        )

    def test_lists_only_this_stores_discounts(self):
        mine = self.discount()
        other_owner, other_store = make_store()
        shelf = StoreCategory.objects.create(store=other_store, name="Other")
        self.discount(store=other_store, created_by=other_owner, store_category=shelf)
        self.assertEqual(self.ids(), {mine.pk})

    def test_newest_first(self):
        first = self.discount()
        second = self.discount()
        third = self.discount()
        base = timezone.now()
        for age, item in enumerate((third, second, first)):
            Discount.objects.filter(pk=item.pk).update(
                created_at=base - timedelta(hours=age + 1)
            )
        result = list(list_store_discounts(self.store))
        self.assertEqual([d.pk for d in result], [third.pk, second.pk, first.pk])

    def test_filter_by_target(self):
        product_discount = self.discount()
        category_discount = self.discount(store_category=self.shelf)
        self.assertEqual(self.ids(target="product"), {product_discount.pk})
        self.assertEqual(self.ids(target="category"), {category_discount.pk})
        self.assertEqual(
            self.ids(), {product_discount.pk, category_discount.pk}
        )

    def test_bad_target_is_rejected(self):
        for bad in ("store", "", "PRODUCT"):
            with self.subTest(target=bad):
                with self.assertRaises(CatalogValidationError):
                    list_store_discounts(self.store, target=bad)

    def test_active_true_returns_only_current(self):
        items = self.states()
        expected = {items["current"].pk, items["windowed"].pk}
        self.assertEqual(self.ids(active=True), expected)

    def test_active_false_returns_the_rest(self):
        items = self.states()
        expected = {
            items["inactive"].pk,
            items["scheduled"].pk,
            items["expired"].pk,
        }
        self.assertEqual(self.ids(active=False), expected)

    def test_active_none_returns_everything(self):
        items = self.states()
        self.assertEqual(self.ids(), {item.pk for item in items.values()})

    def test_list_needs_one_query_for_all_rows(self):
        for _ in range(3):
            self.discount()
        for _ in range(2):
            self.discount(store_category=self.shelf)
        with CaptureQueriesContext(connection) as queries:
            rows = list(list_store_discounts(self.store))
            for row in rows:
                if row.store_product is not None:
                    row.store_product.variant.product.name
                else:
                    row.store_category.name
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(queries), 1)


class GetDiscountTests(SelectorTestBase):
    def test_returns_discount_of_the_store(self):
        item = self.discount()
        self.assertEqual(get_store_discount(self.store, item.pk), item)

    def test_discount_of_other_store_is_not_found(self):
        item = self.discount()
        _, other_store = make_store()
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_discount(other_store, item.pk)

    def test_missing_discount_is_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_discount(self.store, 999999)


class IsCurrentTests(SelectorTestBase):
    def test_python_check_matches_database_filter(self):
        for label, item in self.states().items():
            with self.subTest(state=label):
                in_database = Discount.objects.filter(
                    current_filter(), pk=item.pk
                ).exists()
                self.assertEqual(is_current(item), in_database)

    def test_known_states(self):
        items = self.states()
        self.assertTrue(is_current(items["current"]))
        self.assertTrue(is_current(items["windowed"]))
        self.assertFalse(is_current(items["inactive"]))
        self.assertFalse(is_current(items["scheduled"]))
        self.assertFalse(is_current(items["expired"]))