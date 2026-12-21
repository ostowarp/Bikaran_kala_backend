"""Tests for the Tipax shipment service. The network is faked."""

import json
from unittest import mock

from django.db import connection
from django.test import override_settings
from rest_framework.exceptions import NotFound, ValidationError

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.core.models import AuditLog
from apps.inventory.models import Warehouse
from apps.invoices.models import Invoice
from apps.invoices.rules import STATUS_VOID
from apps.pricing.models import TipaxSettings, TipaxShipment
from apps.pricing.shipping.tipax import shipment_services as services
from apps.pricing.shipping.tipax.client import (
    TipaxClient,
    clear_token_cache,
)
from apps.pricing.shipping.tipax.errors import (
    TipaxAuthError,
    TipaxBadResponseError,
    TipaxCityNotFoundError,
    TipaxNetworkError,
    TipaxNotConfiguredError,
    TipaxRequestRejectedError,
)

from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME, body, login_ok
from .city_base import (
    FARS,
    SHIRAZ,
    CityTestBase,
    make_place_warehouse,
)
from .db_base import WatchedTransport
from .test_shipment_selectors import add_line, make_invoice

Status = TipaxShipment.Status


def audit_count(action):
    return AuditLog.objects.filter(action=action).count()


STORE_MOBILE = "09351112233"
SELLER_MOBILE = "09361112233"
LANDLINE = "02112345678"
AUDIT_OK = "pricing.tipax_shipment_registered"
AUDIT_FAILED = "pricing.tipax_shipment_failed"
SUCCESS_URL = "https://example.com/api/order/callback/success"
FAILURE_URL = "https://example.com/api/order/callback/failure"

OPTIONS = {
    "service_id": 7,
    "payment_type": 80,
    "pickup_type": 2,
    "distribution_type": 3,
    "package_content_id": 11,
    "pack_type": 5,
    "origin_latitude": "35.7",
    "origin_longitude": "51.4",
}

ANSWER = (
    200,
    body(
        {
            "trackingCodesWithTitles": [{"trackingCode": "TRK-777"}],
            "correlationId": "corr-9",
        }
    ),
)


class ServiceTestBase(CityTestBase):
    def setUp(self):
        super().setUp()
        clear_token_cache()
        self.addCleanup(clear_token_cache)
        override = override_settings(
            TIPAX_SUCCESS_CALLBACK_URL=SUCCESS_URL,
            TIPAX_FAILURE_CALLBACK_URL=FAILURE_URL,
        )
        override.enable()
        self.addCleanup(override.disable)
        self.buyer, self.store = make_store()
        self.store.name = "Shop A"
        self.set_phones(STORE_MOBILE, SELLER_MOBILE)
        self.warehouse = make_place_warehouse(
            FARS, SHIRAZ, store=self.store
        )
        product = make_product(store=self.store)
        self.variant = make_variant(
            product,
            weight_grams=250,
            length_mm=100,
            width_mm=50,
            height_mm=10,
        )
        self.invoice = make_invoice(self.buyer, self.warehouse)
        add_line(
            self.invoice,
            self.store,
            self.line_warehouse(),
            self.variant,
            1,
        )

    def line_warehouse(self):
        return self.warehouse

    def set_phones(self, store_phone, seller_phone):
        self.store.phone_number = store_phone
        self.store.save()
        seller = self.store.seller
        seller.phone_number = seller_phone
        seller.save()

    def change_invoice(self, **values):
        Invoice.objects.filter(pk=self.invoice.pk).update(**values)
        self.invoice.refresh_from_db()

    def change_warehouse(self, **values):
        Warehouse.objects.filter(pk=self.warehouse.pk).update(**values)

    def make_client(self, *answers):
        clear_token_cache()
        self.transport = WatchedTransport(login_ok(), *answers)
        return TipaxClient(
            TOKEN_URL,
            API_URL,
            USERNAME,
            PASSWORD,
            transport=self.transport,
        )

    def call(self, client, options=None, actor=None):
        if options is None:
            options = dict(OPTIONS)
        return services.register_shipment(
            store=self.store,
            invoice=self.invoice,
            options=options,
            actor=actor,
            client=client,
        )

    def go(self, *answers, options=None, actor=None):
        client = self.make_client(*answers)
        return self.call(client, options=options, actor=actor)

    def make_row(self, status, code):
        return TipaxShipment.objects.create(
            invoice=self.invoice,
            store=self.store,
            status=status,
            secondary_trace_code=code,
            tracking_code="T-1" if status == Status.REGISTERED else "",
            origin_latitude="1.5",
            origin_longitude="2.5",
        )

    def first_code(self, attempt=1):
        return "bk-%d-%d-%d" % (self.invoice.pk, self.store.pk, attempt)

    def sent_package(self):
        call = self.transport.calls[1]
        return json.loads(call["data"])["packages"][0]


class RegisterSuccessTests(ServiceTestBase):
    def test_registers_and_saves_the_answer(self):
        shipment = self.go(ANSWER)
        row = TipaxShipment.objects.get()
        self.assertEqual(shipment.pk, row.pk)
        self.assertEqual(row.status, Status.REGISTERED)
        self.assertEqual(row.tracking_code, "TRK-777")
        self.assertEqual(row.correlation_id, "corr-9")
        self.assertEqual(row.secondary_trace_code, self.first_code())
        self.assertEqual(row.origin_latitude, "35.7")
        self.assertEqual(row.origin_longitude, "51.4")
        self.assertEqual(row.store_id, self.store.pk)

    def test_order_call_and_trace_code(self):
        self.go(ANSWER)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/OmOrder"))
        order = json.loads(call["data"])
        self.assertEqual(order["secondaryTraceCode"], self.first_code())
        self.assertEqual(len(order["packages"]), 1)

    def test_places_in_the_body(self):
        self.go(ANSWER)
        package = self.sent_package()
        origin = package["origin"]
        self.assertEqual(origin["cityId"], 21)
        self.assertEqual(origin["fullAddress"], self.warehouse.address)
        self.assertEqual(origin["latitude"], "35.7")
        self.assertEqual(origin["longitude"], "51.4")
        self.assertEqual(origin["beneficiary"]["fullName"], "Shop A")
        self.assertEqual(origin["beneficiary"]["mobile"], STORE_MOBILE)
        target = package["destination"]
        self.assertEqual(target["cityId"], 11)
        self.assertEqual(target["fullAddress"], "Street 1")
        self.assertEqual(target["beneficiary"]["fullName"], "Receiver")
        self.assertEqual(target["beneficiary"]["mobile"], "09121234567")

    def test_parcel_and_options_in_the_body(self):
        self.go(ANSWER)
        package = self.sent_package()
        self.assertEqual(package["weight"], 0.25)
        self.assertEqual(package["packageValue"], 100000)
        self.assertEqual(package["length"], 10.0)
        self.assertEqual(package["width"], 5.0)
        self.assertEqual(package["height"], 1.0)
        self.assertEqual(package["serviceId"], 7)
        self.assertEqual(package["paymentType"], 80)
        self.assertEqual(package["pickupType"], 2)
        self.assertEqual(package["distributionType"], 3)
        self.assertEqual(package["packageContentId"], 11)
        self.assertEqual(package["packType"], 5)

    def test_sender_mobile_falls_back_to_the_seller(self):
        self.set_phones(LANDLINE, SELLER_MOBILE)
        self.go(ANSWER)
        origin = self.sent_package()["origin"]
        self.assertEqual(origin["beneficiary"]["mobile"], SELLER_MOBILE)

    def test_no_transaction_during_the_calls(self):
        baseline = len(connection.savepoint_ids)
        self.go(ANSWER)
        self.assertEqual(self.transport.depths, [baseline, baseline])

    def test_row_is_pending_during_the_call(self):
        client = self.make_client(ANSWER)
        seen = []

        def hook(number):
            if number == 2:
                seen.append(
                    list(
                        TipaxShipment.objects.values_list(
                            "status", flat=True
                        )
                    )
                )

        self.transport.hook = hook
        self.call(client)
        self.assertEqual(seen, [["pending"]])

    def test_audit_log_of_the_success(self):
        self.go(ANSWER, actor=self.buyer)
        log = AuditLog.objects.get(action=AUDIT_OK)
        self.assertEqual(log.actor, self.buyer)
        self.assertEqual(log.metadata["tracking_code"], "TRK-777")
        self.assertEqual(
            log.metadata["secondary_trace_code"], self.first_code()
        )

    def test_registered_row_is_returned_without_network(self):
        first = self.go(ANSWER)
        client = self.make_client()
        again = self.call(client)
        self.assertEqual(again.pk, first.pk)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_client_is_built_from_the_settings(self):
        client = self.make_client(ANSWER)
        with mock.patch.object(
            services, "TipaxClient", return_value=client
        ) as made:
            shipment = services.register_shipment(
                store=self.store,
                invoice=self.invoice,
                options=dict(OPTIONS),
            )
        made.assert_called_once_with(
            TOKEN_URL, API_URL, USERNAME, PASSWORD
        )
        self.assertEqual(shipment.status, Status.REGISTERED)


class PreconditionTests(ServiceTestBase):
    def assert_rejected(self, error_class, options=None):
        with self.assertRaises(error_class):
            self.go(options=options)
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])

    def test_void_invoice(self):
        self.change_invoice(status=STATUS_VOID)
        self.assert_rejected(ValidationError)

    def test_store_without_lines(self):
        _, other = make_store()
        with self.assertRaises(NotFound):
            services.register_shipment(
                store=other,
                invoice=self.invoice,
                options=dict(OPTIONS),
                client=self.make_client(),
            )
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])

    def test_destination_city_not_found(self):
        self.change_invoice(delivery_city="Nowhere")
        self.assert_rejected(TipaxCityNotFoundError)

    def test_origin_city_not_found(self):
        self.change_warehouse(city="Nowhere")
        self.assert_rejected(TipaxCityNotFoundError)

    def test_no_mobile_for_the_sender(self):
        self.set_phones(LANDLINE, "02187654321")
        self.assert_rejected(ValidationError)

    def test_no_mobile_for_the_receiver(self):
        self.change_invoice(counterparty_phone=LANDLINE)
        self.assert_rejected(ValidationError)

    def test_bad_latitude(self):
        options = dict(OPTIONS, origin_latitude="abc")
        self.assert_rejected(ValidationError, options=options)

    def test_bad_longitude(self):
        options = dict(OPTIONS, origin_longitude="200")
        self.assert_rejected(ValidationError, options=options)

    def test_empty_origin_address(self):
        self.change_warehouse(address="")
        self.assert_rejected(ValidationError)

    def test_empty_delivery_address(self):
        self.invoice.delivery_address = ""
        self.assert_rejected(ValidationError)

    def test_empty_receiver_name(self):
        self.invoice.counterparty_name = ""
        self.assert_rejected(ValidationError)

    def test_missing_option(self):
        options = dict(OPTIONS)
        del options["service_id"]
        self.assert_rejected(ValueError, options=options)

    def test_not_configured(self):
        TipaxSettings.objects.filter(pk=1).update(username="")
        with self.assertRaises(TipaxNotConfiguredError):
            services.register_shipment(
                store=self.store,
                invoice=self.invoice,
                options=dict(OPTIONS),
            )
        self.assertEqual(TipaxShipment.objects.count(), 0)


class AttemptTests(ServiceTestBase):
    def test_pending_row_blocks_a_new_call(self):
        self.make_row(Status.PENDING, "old-1")
        with self.assertRaises(services.TipaxShipmentConflictError) as ctx:
            self.go(ANSWER)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_new_attempt_after_a_failed_row(self):
        self.make_row(Status.FAILED, self.first_code())
        shipment = self.go(ANSWER)
        self.assertEqual(
            shipment.secondary_trace_code, self.first_code(2)
        )
        self.assertEqual(shipment.status, Status.REGISTERED)
        self.assertEqual(TipaxShipment.objects.count(), 2)

    def test_same_code_at_the_same_time(self):
        self.make_row(Status.FAILED, self.first_code())
        with mock.patch.object(services, "_next_attempt", return_value=1):
            with self.assertRaises(
                services.TipaxShipmentConflictError
            ) as ctx:
                self.go(ANSWER)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)


class DefiniteFailureTests(ServiceTestBase):
    def assert_failed(self, error_class, *answers):
        with self.assertRaises(error_class):
            self.go(*answers, actor=self.buyer)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.FAILED)
        self.assertEqual(row.tracking_code, "")
        self.assertTrue(row.error_message)
        self.assertEqual(audit_count(AUDIT_FAILED), 1)
        return row

    def test_400_is_a_failure(self):
        answer = (400, body({"message": "bad " + PASSWORD}))
        row = self.assert_failed(TipaxRequestRejectedError, answer)
        self.assertIn("400", row.error_message)
        self.assertNotIn(PASSWORD, row.error_message)
        log = AuditLog.objects.get(action=AUDIT_FAILED)
        self.assertNotIn(PASSWORD, str(log.metadata))

    def test_422_is_a_failure(self):
        self.assert_failed(TipaxRequestRejectedError, (422, b"{}"))

    def test_auth_error_is_a_failure(self):
        self.assert_failed(
            TipaxAuthError, (401, b""), login_ok(), (401, b"")
        )

    def test_a_failed_row_allows_a_new_attempt(self):
        self.assert_failed(TipaxRequestRejectedError, (400, b"{}"))
        shipment = self.go(ANSWER)
        self.assertEqual(shipment.status, Status.REGISTERED)
        self.assertEqual(TipaxShipment.objects.count(), 2)


class UnknownResultTests(ServiceTestBase):
    def assert_pending(self, error_class, *answers):
        with self.assertRaises(error_class):
            self.go(*answers)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.PENDING)
        self.assertEqual(row.tracking_code, "")
        self.assertEqual(audit_count(AUDIT_FAILED), 0)
        self.assertEqual(audit_count(AUDIT_OK), 0)

    def test_network_error(self):
        self.assert_pending(TipaxNetworkError, OSError("boom"))
        self.assertEqual(len(self.transport.calls), 2)

    def test_server_error(self):
        self.assert_pending(TipaxRequestRejectedError, (500, b"{}"))

    def test_timeout_status(self):
        self.assert_pending(TipaxRequestRejectedError, (408, b"{}"))

    def test_answer_is_not_json(self):
        self.assert_pending(TipaxBadResponseError, (200, b"not json"))

    def test_answer_without_a_tracking_code(self):
        answer = (200, body({"trackingCodesWithTitles": []}))
        self.assert_pending(TipaxBadResponseError, answer)

    def test_success_flag_is_false(self):
        answer = (200, body({"isSuccess": False, "message": "x"}))
        self.assert_pending(TipaxRequestRejectedError, answer)

    def test_pending_row_blocks_the_next_call(self):
        self.assert_pending(TipaxRequestRejectedError, (500, b"{}"))
        with self.assertRaises(services.TipaxShipmentConflictError):
            self.go(ANSWER)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)


class CentralWarehouseTests(ServiceTestBase):
    def line_warehouse(self):
        return make_place_warehouse(FARS, SHIRAZ)

    def test_central_warehouse_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.go()
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])
