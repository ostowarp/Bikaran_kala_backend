"""Tests: an order placed online can be shipped with Tipax.

The network is faked. Nothing here sends a real request.
"""

import json

from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant
from apps.inventory.models import Warehouse
from apps.invoices.rules import STATUS_VOID
from apps.invoices.selectors import get_store_online_invoice
from apps.invoices.tests.test_online_place import PlaceBase
from apps.pricing.models import (
    TipaxCity,
    TipaxSettings,
    TipaxShipment,
    TipaxState,
)
from apps.pricing.shipping.tipax import shipment_services as services
from apps.pricing.shipping.tipax.client import (
    TipaxClient,
    clear_token_cache,
)
from apps.pricing.shipping.tipax.errors import TipaxError
from apps.pricing.shipping.tipax.normalize import normalize_title
from apps.pricing.tests.tipax.base import (
    API_URL,
    PASSWORD,
    TOKEN_URL,
    USERNAME,
    body,
    login_ok,
)
from apps.pricing.tests.tipax.city_base import FARS, SHIRAZ, TEHRAN
from apps.pricing.tests.tipax.db_base import WatchedTransport, make_settings
from apps.pricing.tests.tipax.test_shipment_services import ANSWER, OPTIONS
from apps.stores.models import Store

Status = TipaxShipment.Status
SUCCESS_URL = "https://example.com/api/order/callback/success"
FAILURE_URL = "https://example.com/api/order/callback/failure"
MOBILE_A = "09351112233"
MOBILE_B = "09361112244"
REFUSED = (400, body({"message": "bad"}))
ANSWER_B = (
    200,
    body(
        {
            "trackingCodesWithTitles": [{"trackingCode": "TRK-888"}],
            "correlationId": "corr-10",
        }
    ),
)


class ShipBase(PlaceBase):
    """A placed order, a synced city cache and a faked Tipax."""

    def setUp(self):
        super().setUp()
        clear_token_cache()
        self.addCleanup(clear_token_cache)
        self.enterContext(
            override_settings(
                TIPAX_SUCCESS_CALLBACK_URL=SUCCESS_URL,
                TIPAX_FAILURE_CALLBACK_URL=FAILURE_URL,
            )
        )
        self.make_cities()
        self.receiver["province"] = TEHRAN
        self.receiver["city"] = TEHRAN
        self.ready(self.store, self.variant, MOBILE_A)

    def make_cities(self):
        make_settings()
        TipaxSettings.objects.filter(pk=1).update(
            synced_base_url=API_URL, synced_at=timezone.now()
        )
        for number, title in ((1, TEHRAN), (2, FARS)):
            TipaxState.objects.create(
                tipax_id=number,
                title=title,
                search_title=normalize_title(title),
            )
        for number, title, state in ((11, TEHRAN, 1), (21, SHIRAZ, 2)):
            TipaxCity.objects.create(
                tipax_id=number,
                tipax_state_id=state,
                title=title,
                search_title=normalize_title(title),
            )

    def ready(self, store, variant, mobile):
        """Give the seller what a Tipax parcel needs."""
        Store.objects.filter(pk=store.pk).update(phone_number=mobile)
        Warehouse.objects.filter(store=store).update(
            province=FARS, city=SHIRAZ, address="Street 5"
        )
        ProductVariant.objects.filter(pk=variant.pk).update(
            weight_grams=250,
            length_mm=100,
            width_mm=50,
            height_mm=10,
        )

    def ship(self, store, invoice, *answers):
        clear_token_cache()
        self.transport = WatchedTransport(login_ok(), *answers)
        client = TipaxClient(
            TOKEN_URL,
            API_URL,
            USERNAME,
            PASSWORD,
            transport=self.transport,
        )
        return services.register_shipment(
            store=Store.objects.get(pk=store.pk),
            invoice=invoice,
            options=dict(OPTIONS),
            actor=None,
            client=client,
        )

    def package(self):
        data = self.transport.calls[1]["data"]
        return json.loads(data)["packages"][0]


class ShipPlacedOrderTests(ShipBase):
    def test_placed_order_is_registered_with_tipax(self):
        invoice, _ref = self.place([self.item_row(quantity=2)])
        invoice.refresh_from_db()
        self.assertEqual(invoice.delivery_city, TEHRAN)
        self.assertEqual(invoice.delivery_address, "Valiasr St 10")
        shipment = self.ship(self.store, invoice, ANSWER)
        self.assertEqual(shipment.status, Status.REGISTERED)
        self.assertEqual(shipment.tracking_code, "TRK-777")
        self.assertEqual(shipment.invoice_id, invoice.pk)
        target = self.package()["destination"]
        self.assertEqual(target["cityId"], 11)
        self.assertEqual(target["fullAddress"], "Valiasr St 10")
        self.assertEqual(target["beneficiary"]["fullName"], "Reza Ahmadi")
        self.assertEqual(target["beneficiary"]["mobile"], "09121234567")
        self.assertEqual(self.package()["origin"]["cityId"], 21)

    def test_two_sellers_get_two_parcels(self):
        second, other = self.second_seller()
        self.ready(other, second, MOBILE_B)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        invoice, _ref = self.place(rows, total=280000)
        first = self.ship(self.store, invoice, ANSWER)
        last = self.ship(other, invoice, ANSWER_B)
        self.assertEqual(TipaxShipment.objects.count(), 2)
        self.assertEqual(first.store_id, self.store.pk)
        self.assertEqual(last.store_id, other.pk)
        self.assertEqual(first.tracking_code, "TRK-777")
        self.assertEqual(last.tracking_code, "TRK-888")
        code = "bk-%d-%d-1" % (invoice.pk, other.pk)
        self.assertEqual(last.secondary_trace_code, code)
        self.assertNotEqual(
            first.secondary_trace_code, last.secondary_trace_code
        )

    def test_void_invoice_is_refused(self):
        invoice, _ref = self.place([self.item_row()], total=140000)
        invoice.status = STATUS_VOID
        invoice.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            self.ship(self.store, invoice, ANSWER)
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])

    def test_definite_refusal_is_saved_as_failed(self):
        invoice, _ref = self.place([self.item_row()], total=140000)
        with self.assertRaises(TipaxError):
            self.ship(self.store, invoice, REFUSED)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.FAILED)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "issued")
        self.assertEqual(self.left(), 9)

    def test_other_store_does_not_see_the_invoice(self):
        invoice, _ref = self.place([self.item_row()], total=140000)
        _owner, third, _wh = self.other_seller()
        self.assertIsNone(get_store_online_invoice(third, invoice.pk))
        found = get_store_online_invoice(self.store, invoice.pk)
        self.assertEqual(found.pk, invoice.pk)