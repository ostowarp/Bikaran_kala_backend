from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.catalog.factories import client_for, items

from .api_base import DiscountApiBase

ROW_FIELDS = {
    "id", "target_type", "store_product", "store_category", "target_name",
    "percent", "channel", "starts_at", "ends_at", "is_active", "is_current",
    "created_at", "updated_at",
}
MISSING_ID = 999999


class DiscountListApiTests(DiscountApiBase):
    def rows(self, query=""):
        response = self.client.get(self.list_url(query))
        self.assertEqual(response.status_code, 200)
        return items(response)

    def ids(self, query=""):
        return {row["id"] for row in self.rows(query)}

    def make_states(self):
        now = timezone.now()
        day = timedelta(days=1)
        return {
            "current": self.discount(),
            "inactive": self.discount(is_active=False),
            "scheduled": self.discount(starts_at=now + day),
            "expired": self.discount(ends_at=now - day),
        }

    def test_list_row_shape(self):
        self.discount()
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), ROW_FIELDS)

    def test_product_row_names_the_variant(self):
        item = self.discount(percent=15, channel="marketplace")
        row = self.rows()[0]
        self.assertEqual(row["id"], item.pk)
        self.assertEqual(row["target_type"], "product")
        self.assertEqual(row["store_product"], self.offer.pk)
        self.assertIsNone(row["store_category"])
        self.assertEqual(row["target_name"], "Zorbax Alpha - Red")
        self.assertEqual(row["percent"], 15)
        self.assertEqual(row["channel"], "marketplace")
        self.assertTrue(row["is_current"])

    def test_category_row(self):
        self.discount(store_category=self.shelf, percent=30)
        row = self.rows()[0]
        self.assertEqual(row["target_type"], "category")
        self.assertEqual(row["store_category"], self.shelf.pk)
        self.assertIsNone(row["store_product"])
        self.assertEqual(row["target_name"], "Drinks")

    def test_list_only_own_store(self):
        mine = self.discount()
        self.discount(
            store=self.other_store,
            created_by=self.other_owner,
            store_category=self.foreign_shelf,
        )
        self.assertEqual(self.ids(), {mine.pk})

    def test_list_is_paginated(self):
        for _ in range(21):
            self.discount()
        self.assertEqual(len(self.rows()), 20)

    def test_filter_by_target(self):
        product_discount = self.discount()
        category_discount = self.discount(store_category=self.shelf)
        self.assertEqual(self.ids("target=product"), {product_discount.pk})
        self.assertEqual(self.ids("target=category"), {category_discount.pk})
        self.assertEqual(
            self.ids(), {product_discount.pk, category_discount.pk}
        )

    def test_filter_by_active(self):
        states = self.make_states()
        self.assertEqual(self.ids("active=true"), {states["current"].pk})
        self.assertEqual(
            self.ids("active=false"),
            {
                states["inactive"].pk,
                states["scheduled"].pk,
                states["expired"].pk,
            },
        )
        self.assertEqual(self.ids(), {item.pk for item in states.values()})

    def test_bad_filters_are_rejected(self):
        for query in ("target=store", "target=PRODUCT", "active=maybe"):
            with self.subTest(query=query):
                response = self.client.get(self.list_url(query))
                self.assertEqual(response.status_code, 400)

    def test_is_current_flag(self):
        states = self.make_states()
        flags = {row["id"]: row["is_current"] for row in self.rows()}
        self.assertTrue(flags[states["current"].pk])
        self.assertFalse(flags[states["inactive"].pk])
        self.assertFalse(flags[states["scheduled"].pk])
        self.assertFalse(flags[states["expired"].pk])

    def count_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        return len(queries)

    def test_query_count_does_not_grow_with_rows(self):
        self.discount()
        before = self.count_queries()
        for _ in range(4):
            self.discount()
            self.discount(store_category=self.shelf)
        after = self.count_queries()
        self.assertEqual(before, after)

    def test_view_member_can_list(self):
        self.discount()
        response = self.view_member().get(self.list_url())
        self.assertEqual(response.status_code, 200)

    def test_outsider_is_refused(self):
        self.discount()
        response = client_for(self.other_owner).get(self.list_url())
        self.assertEqual(response.status_code, 404)


class DiscountDetailApiTests(DiscountApiBase):
    def test_detail_returns_the_discount(self):
        item = self.discount(percent=40)
        response = self.client.get(self.detail_url(item))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), ROW_FIELDS)
        self.assertEqual(response.data["id"], item.pk)
        self.assertEqual(response.data["percent"], 40)

    def test_discount_of_other_store_is_not_found(self):
        foreign = self.discount(
            store=self.other_store,
            created_by=self.other_owner,
            store_category=self.foreign_shelf,
        )
        response = self.client.get(self.detail_url(foreign))
        self.assertEqual(response.status_code, 404)

    def test_missing_discount_is_not_found(self):
        url = reverse(
            "store-discount-detail", args=[self.store.pk, MISSING_ID]
        )
        self.assertEqual(self.client.get(url).status_code, 404)