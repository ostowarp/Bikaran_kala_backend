"""The read-only report of how places match the Tipax cities."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.inventory.models import Warehouse
from apps.pricing.models import TipaxSettings
from apps.stores.models import Store

from .city_base import (
    FARS,
    SHIRAZ,
    SHIRAZ_ARABIC,
    TEHRAN,
    CityApiBase,
    make_place_store,
    make_place_warehouse,
)

ROW_KEYS = {
    "source",
    "id",
    "store_id",
    "province",
    "city",
    "status",
    "tipax_city_id",
    "tipax_city_title",
}


class ReportTests(CityApiBase):
    def setUp(self):
        super().setUp()
        self.add_state(5, "Dup")
        self.add_city(51, "DupCity", 5)
        self.add_city(52, "DupCity", 5)
        self.ok = make_place_store(TEHRAN, TEHRAN)
        self.fars = make_place_store(FARS, SHIRAZ_ARABIC)
        blank = make_place_store("", "")
        wrong = make_place_store(TEHRAN, SHIRAZ)
        dup = make_place_store("Dup", "DupCity")
        self.central = make_place_warehouse(TEHRAN, TEHRAN)
        self.owned = make_place_warehouse(FARS, TEHRAN, store=self.fars)
        lost = make_place_warehouse(FARS, "Nowhere")
        twin = make_place_warehouse("Dup", "DupCity")
        self.expect = {
            ("store", self.ok.pk): "matched",
            ("store", self.fars.pk): "matched",
            ("store", blank.pk): "not_found",
            ("store", wrong.pk): "not_found",
            ("store", dup.pk): "ambiguous",
            ("warehouse", self.central.pk): "matched",
            ("warehouse", self.owned.pk): "matched",
            ("warehouse", lost.pk): "not_found",
            ("warehouse", twin.pk): "ambiguous",
        }

    def get(self, **params):
        params.setdefault("page_size", 100)
        return self.admin.get(self.report_url, params)

    def rows(self, **params):
        response = self.get(**params)
        self.assertEqual(response.status_code, 200)
        data = response.json()["results"]
        return {(row["source"], row["id"]): row for row in data}

    def test_statuses(self):
        rows = self.rows()
        for key, status in self.expect.items():
            with self.subTest(key=key):
                self.assertEqual(rows[key]["status"], status)

    def test_matched_city_is_shown(self):
        rows = self.rows()
        self.assertEqual(rows[("store", self.ok.pk)]["tipax_city_id"], 11)
        self.assertEqual(
            rows[("store", self.ok.pk)]["tipax_city_title"], TEHRAN
        )
        self.assertEqual(rows[("store", self.fars.pk)]["tipax_city_id"], 21)
        owned = rows[("warehouse", self.owned.pk)]
        self.assertEqual(owned["tipax_city_id"], 22)

    def test_unmatched_rows_have_no_city(self):
        for key, row in self.rows().items():
            if self.expect.get(key) in ("not_found", "ambiguous"):
                with self.subTest(key=key):
                    self.assertIsNone(row["tipax_city_id"])
                    self.assertIsNone(row["tipax_city_title"])

    def test_row_fields_and_original_text(self):
        rows = self.rows()
        row = rows[("store", self.fars.pk)]
        self.assertEqual(set(row), ROW_KEYS)
        self.assertEqual(row["province"], FARS)
        self.assertEqual(row["city"], SHIRAZ_ARABIC)

    def test_store_id(self):
        rows = self.rows()
        self.assertEqual(
            rows[("store", self.ok.pk)]["store_id"], self.ok.pk
        )
        owned = rows[("warehouse", self.owned.pk)]
        self.assertEqual(owned["store_id"], self.fars.pk)
        central = rows[("warehouse", self.central.pk)]
        self.assertIsNone(central["store_id"])

    def test_stores_come_first_and_ids_grow(self):
        results = self.get().json()["results"]
        sources = [row["source"] for row in results]
        self.assertEqual(
            sources, sorted(sources, key=lambda name: name != "store")
        )
        for source in ("store", "warehouse"):
            ids = [r["id"] for r in results if r["source"] == source]
            self.assertEqual(ids, sorted(ids))

    def test_status_filter(self):
        for status in ("matched", "not_found", "ambiguous"):
            with self.subTest(status=status):
                rows = self.rows(status=status)
                for row in rows.values():
                    self.assertEqual(row["status"], status)
                for key, expected in self.expect.items():
                    self.assertEqual(key in rows, expected == status)

    def test_source_filter(self):
        for source in ("store", "warehouse"):
            with self.subTest(source=source):
                rows = self.rows(source=source)
                for row in rows.values():
                    self.assertEqual(row["source"], source)
                for key in self.expect:
                    self.assertEqual(key in rows, key[0] == source)

    def test_both_filters(self):
        rows = self.rows(source="warehouse", status="matched")
        wanted = {
            key
            for key, status in self.expect.items()
            if key[0] == "warehouse" and status == "matched"
        }
        self.assertEqual(set(rows), wanted)

    def test_bad_filters_are_refused(self):
        self.assertEqual(self.get(source="shop").status_code, 400)
        self.assertEqual(self.get(status="done").status_code, 400)

    def test_pagination(self):
        total = Store.objects.count() + Warehouse.objects.count()
        first = self.get(page_size=2).json()
        second = self.get(page_size=2, page=2).json()
        self.assertEqual(first["count"], total)
        self.assertEqual(len(first["results"]), 2)
        self.assertEqual(len(second["results"]), 2)
        keys = {(r["source"], r["id"]) for r in first["results"]}
        for row in second["results"]:
            self.assertNotIn((row["source"], row["id"]), keys)

    def test_not_synced_gives_503(self):
        TipaxSettings.objects.filter(pk=1).update(synced_at=None)
        self.assertEqual(self.get().status_code, 503)

    def test_queries_do_not_grow_with_the_rows(self):
        self.get()

        def count():
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(self.get().status_code, 200)
            return len(captured)

        before = count()
        for _ in range(5):
            make_place_store(TEHRAN, TEHRAN)
            make_place_warehouse(FARS, SHIRAZ)
        self.assertEqual(count(), before)

    def test_report_changes_nothing(self):
        before = (
            Store.objects.count(),
            Warehouse.objects.count(),
            TipaxSettings.objects.get(pk=1).updated_at,
        )
        self.get()
        after = (
            Store.objects.count(),
            Warehouse.objects.count(),
            TipaxSettings.objects.get(pk=1).updated_at,
        )
        self.assertEqual(before, after)