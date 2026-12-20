"""Tests of the callback urls that Tipax needs with every order.

The urls come from the Django settings. A bad url stops the
registration before any row is saved and before any network call.
"""

import json

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.invoices.rules import STATUS_VOID
from apps.pricing.models import TipaxShipment
from apps.pricing.shipping.tipax import shipment_rules as rules
from apps.pricing.shipping.tipax import shipment_services as services
from apps.pricing.shipping.tipax.errors import TipaxNotConfiguredError

from .test_shipment_api import ShipmentApiBase
from .test_shipment_services import (
    ANSWER,
    AUDIT_FAILED,
    AUDIT_OK,
    FAILURE_URL,
    OPTIONS,
    SUCCESS_URL,
    ServiceTestBase,
    Status,
    audit_count,
)

GOOD = "https://example.com/api/order/callback/success"


class CleanCallbackUrlTests(SimpleTestCase):
    def test_good_url_is_returned(self):
        self.assertEqual(rules.clean_callback_url(GOOD), GOOD)

    def test_url_is_trimmed(self):
        padded = "  " + GOOD + " \r\n"
        self.assertEqual(rules.clean_callback_url(padded), GOOD)

    def test_host_port_and_query_are_allowed(self):
        good = (
            "https://example.com",
            "https://example.com:8443/ok",
            "https://example.com/ok?a=1",
        )
        for value in good:
            with self.subTest(value=value):
                self.assertEqual(rules.clean_callback_url(value), value)

    def test_bad_urls_rejected(self):
        bad = (
            None,
            5,
            b"https://example.com",
            "",
            "   ",
            "http://example.com/ok",
            "ftp://example.com/ok",
            "example.com/ok",
            "//example.com/ok",
            "https://",
            "https:///ok",
            "https://@/ok",
            "https://exa mple.com/ok",
            "https://example.com/a\tb",
            "https://example.com/\u0627",
            "https://\u0645\u062b\u0627\u0644.ir/ok",
        )
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(rules.ShipmentRuleError):
                    rules.clean_callback_url(value)

    def test_error_carries_message(self):
        with self.assertRaises(rules.ShipmentRuleError) as ctx:
            rules.clean_callback_url("")
        self.assertTrue(ctx.exception.message)

    def test_length_limit(self):
        limit = rules.CALLBACK_URL_MAX_LENGTH
        self.assertEqual(limit, 500)
        base = "https://example.com/"
        longest = base + "a" * (limit - len(base))
        self.assertEqual(len(longest), limit)
        self.assertEqual(rules.clean_callback_url(longest), longest)
        with self.assertRaises(rules.ShipmentRuleError):
            rules.clean_callback_url(longest + "a")


class UrlsInBodyTests(ServiceTestBase):
    def sent_body(self):
        return json.loads(self.transport.calls[1]["data"])

    def test_both_urls_are_sent_at_top_level(self):
        self.go(ANSWER)
        sent = self.sent_body()
        self.assertEqual(sent["successCallbackUrl"], SUCCESS_URL)
        self.assertEqual(sent["failureCallbackUrl"], FAILURE_URL)
        self.assertNotIn("successCallbackUrl", sent["packages"][0])
        self.assertNotIn("failureCallbackUrl", sent["packages"][0])

    def test_urls_are_trimmed_before_sending(self):
        with override_settings(
            TIPAX_SUCCESS_CALLBACK_URL="  " + SUCCESS_URL + " ",
            TIPAX_FAILURE_CALLBACK_URL=FAILURE_URL + "\n",
        ):
            self.go(ANSWER)
        sent = self.sent_body()
        self.assertEqual(sent["successCallbackUrl"], SUCCESS_URL)
        self.assertEqual(sent["failureCallbackUrl"], FAILURE_URL)


class BadUrlTests(ServiceTestBase):
    def assert_stopped(self, **bad):
        with override_settings(**bad):
            with self.assertRaises(TipaxNotConfiguredError) as ctx:
                self.go(ANSWER)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(audit_count(AUDIT_OK), 0)
        self.assertEqual(audit_count(AUDIT_FAILED), 0)

    def test_empty_success_url(self):
        self.assert_stopped(TIPAX_SUCCESS_CALLBACK_URL="")

    def test_empty_failure_url(self):
        self.assert_stopped(TIPAX_FAILURE_CALLBACK_URL="")

    def test_http_success_url(self):
        self.assert_stopped(
            TIPAX_SUCCESS_CALLBACK_URL="http://example.com/ok"
        )

    def test_http_failure_url(self):
        self.assert_stopped(
            TIPAX_FAILURE_CALLBACK_URL="http://example.com/no"
        )

    def test_both_empty(self):
        self.assert_stopped(
            TIPAX_SUCCESS_CALLBACK_URL="",
            TIPAX_FAILURE_CALLBACK_URL="",
        )

    def test_message_does_not_show_the_url(self):
        secret = "http://leak-check.example.com/x"
        with override_settings(TIPAX_SUCCESS_CALLBACK_URL=secret):
            with self.assertRaises(TipaxNotConfiguredError) as ctx:
                self.go(ANSWER)
        self.assertNotIn("leak-check", str(ctx.exception.detail))


class UrlCheckOrderTests(ServiceTestBase):
    def bad(self):
        return override_settings(TIPAX_SUCCESS_CALLBACK_URL="")

    def test_registered_row_is_returned_without_urls(self):
        row = self.make_row(Status.REGISTERED, "old-1")
        with self.bad():
            shipment = self.go(ANSWER)
        self.assertEqual(shipment.pk, row.pk)
        self.assertEqual(self.transport.calls, [])

    def test_pending_row_gives_conflict_before_urls(self):
        self.make_row(Status.PENDING, "old-1")
        with self.bad():
            with self.assertRaises(services.TipaxShipmentConflictError):
                self.go(ANSWER)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_void_invoice_is_checked_before_urls(self):
        self.change_invoice(status=STATUS_VOID)
        with self.bad():
            with self.assertRaises(ValidationError):
                self.go(ANSWER)

    def test_missing_options_are_checked_before_urls(self):
        options = dict(OPTIONS)
        del options["service_id"]
        with self.bad():
            with self.assertRaises(ValueError):
                self.go(ANSWER, options=options)

    def test_bad_coordinate_is_checked_before_urls(self):
        options = dict(OPTIONS, origin_latitude="abc")
        with self.bad():
            with self.assertRaises(ValidationError):
                self.go(ANSWER, options=options)
        self.assertEqual(TipaxShipment.objects.count(), 0)

    def test_failed_row_does_not_skip_the_check(self):
        self.make_row(Status.FAILED, "old-1")
        with self.bad():
            with self.assertRaises(TipaxNotConfiguredError):
                self.go(ANSWER)
        self.assertEqual(TipaxShipment.objects.count(), 1)
        self.assertEqual(self.transport.calls, [])


class ApiBadUrlTests(ShipmentApiBase):
    def test_bad_url_gives_503_and_no_row(self):
        with override_settings(TIPAX_FAILURE_CALLBACK_URL=""):
            response = self.post_as(self.shipper)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])