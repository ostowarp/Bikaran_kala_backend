"""API: taken_from shows where the sent units came out of."""
from decimal import Decimal
from types import SimpleNamespace

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext

from apps.inventory.tests.transfers.test_location_api import (
    INTERNAL, ApiBase, list_url,
)
from apps.inventory.transfers import selectors, services
from apps.inventory.transfers.serializers import (
    AdminStockTransferSerializer, SellerTransferLineSerializer,
)


class TakenBase(ApiBase):
    def body(self, quantity="5", kind=INTERNAL, to=None, **line):
        row = {"variant_id": self.variant.pk, "quantity": quantity, **line}
        return {
            "kind": kind,
            "from_warehouse_id": self.wh.pk,
            "to_warehouse_id": (to or self.wh2).pk,
            "lines": [row],
        }

    def create(self, **kwargs):
        response = self.client.post(
            list_url(self.store.pk), self.body(**kwargs), format="json"
        )
        self.assertEqual(response.status_code, 201)
        return response

    def taken(self, response):
        return response.data["lines"][0]["taken_from"]


class TakenFromTests(TakenBase):
    def test_chosen_place_is_shown(self):
        taken = self.taken(self.create(location_id=self.a.pk))
        self.assertEqual(
            taken["locations"],
            [{
                "location_id": self.a.pk,
                "code": self.a.code,
                "quantity": "5.000",
            }],
        )

    def test_automatic_take_is_shown(self):
        taken = self.taken(self.create())
        self.assertEqual(Decimal(taken["unplaced"]), Decimal("1"))
        total = sum(Decimal(x["quantity"]) for x in taken["locations"])
        self.assertEqual(total, Decimal("4"))

    def test_detail_shows_the_same(self):
        created = self.create(location_id=self.a.pk)
        url = f"{list_url(self.store.pk)}{created.data['id']}/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.taken(response), self.taken(created))

    def test_requested_transfer_has_none(self):
        response = self.create(kind="seller_to_platform", to=self.central)
        self.assertIsNone(self.taken(response))
        self.assert_untouched()

    def test_admin_serializer_has_no_taken_from(self):
        created = self.create(location_id=self.a.pk)
        transfer = selectors.get_transfer(created.data["id"])
        line = AdminStockTransferSerializer(transfer).data["lines"][0]
        self.assertNotIn("taken_from", line)


class ListTests(TakenBase):
    def get_list(self):
        response = self.client.get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)
        return response

    def count_queries(self):
        with CaptureQueriesContext(connection) as queries:
            self.get_list()
        return len(queries)

    def test_list_shows_taken_from_of_each_transfer(self):
        self.create(location_id=self.a.pk, quantity="2")
        self.create(location_id=self.b.pk, quantity="1")
        rows = self.get_list().data["results"]
        self.assertEqual(len(rows), 2)
        codes = {
            row["lines"][0]["taken_from"]["locations"][0]["code"]
            for row in rows
        }
        self.assertEqual(codes, {"A-1", "B-1"})

    def test_query_count_does_not_grow_with_transfers(self):
        self.create(quantity="1")
        self.get_list()
        few = self.count_queries()
        self.create(quantity="1")
        self.create(quantity="1")
        self.assertEqual(self.count_queries(), few)


class LineValueTests(SimpleTestCase):
    def value(self, **attrs):
        line = SimpleNamespace(**attrs)
        return SellerTransferLineSerializer().get_taken_from(line)

    def test_missing_or_empty_is_none(self):
        self.assertIsNone(self.value())
        self.assertIsNone(self.value(taken_sources=None))
        self.assertIsNone(self.value(taken_sources={}))

    def test_filled_value_is_kept(self):
        sources = {"unplaced": "1.000", "locations": []}
        self.assertEqual(self.value(taken_sources=sources), sources)


class ReferenceTests(SimpleTestCase):
    def test_selector_uses_the_service_reference(self):
        self.assertEqual(
            selectors.MOVEMENT_REFERENCE, services.REFERENCE_TYPE
        )