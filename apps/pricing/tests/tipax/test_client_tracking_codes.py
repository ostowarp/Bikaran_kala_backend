"""Tipax client: tracking by tracking codes. No network."""

import json

from apps.pricing.shipping.tipax.errors import (
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from .base import API_URL, TOKEN, ClientTestBase, body, login_ok

CODES_URL = API_URL + "/api/OM/v4/Tracking/ByTrackingCode"
RECORD = {"trackingCode": "T1", "secondaryTraceCode": "bk-7-12-1"}


class TrackingByCodesTests(ClientTestBase):
    def test_posts_the_codes_as_a_json_array(self):
        client = self.make(login_ok(), (200, body([RECORD])))
        result = client.get_tracking_by_codes(["T1", "T2"])
        self.assertEqual(result, [RECORD])
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], CODES_URL)
        self.assertEqual(json.loads(call["data"]), ["T1", "T2"])
        headers = call["headers"]
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)

    def test_codes_are_trimmed_and_the_list_is_not_changed(self):
        codes = [" T1 ", "T2"]
        client = self.make(login_ok(), (200, body([])))
        client.get_tracking_by_codes(codes)
        self.assertEqual(codes, [" T1 ", "T2"])
        sent = json.loads(self.transport.calls[1]["data"])
        self.assertEqual(sent, ["T1", "T2"])

    def test_a_tuple_is_accepted(self):
        client = self.make(login_ok(), (200, body([RECORD])))
        result = client.get_tracking_by_codes(("T1",))
        self.assertEqual(result, [RECORD])
        sent = json.loads(self.transport.calls[1]["data"])
        self.assertEqual(sent, ["T1"])

    def test_empty_answer_is_an_empty_list(self):
        client = self.make(login_ok(), (200, body([])))
        self.assertEqual(client.get_tracking_by_codes(["T1"]), [])

    def test_wrapped_answer_is_unwrapped(self):
        payload = {"data": [RECORD], "isSuccess": True}
        client = self.make(login_ok(), (200, body(payload)))
        result = client.get_tracking_by_codes(["T1"])
        self.assertEqual(result, [RECORD])

    def test_codes_must_be_a_non_empty_list_of_strings(self):
        client = self.make()
        bad = (
            [],
            (),
            None,
            "T1",
            {"T1"},
            [""],
            ["  "],
            [None],
            [7],
            ["T1", ""],
            ["T1", 7],
        )
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    client.get_tracking_by_codes(value)
        self.assertEqual(self.transport.calls, [])

    def test_answer_must_be_a_list_of_records(self):
        client = self.make(
            login_ok(),
            (200, body({"a": 1})),
            (200, body(["x"])),
            (200, b""),
        )
        for _ in range(3):
            with self.assertRaises(TipaxBadResponseError):
                client.get_tracking_by_codes(["T1"])

    def test_retried_once_after_a_network_failure(self):
        client = self.make(
            login_ok(), OSError("down"), (200, body([RECORD]))
        )
        result = client.get_tracking_by_codes(["T1"])
        self.assertEqual(result, [RECORD])
        first, second = self.transport.calls[1:]
        self.assertEqual(first["method"], "POST")
        self.assertEqual(second["method"], "POST")
        self.assertEqual(first["url"], second["url"])
        self.assertEqual(first["data"], second["data"])

    def test_gives_up_after_two_network_failures(self):
        client = self.make(login_ok(), OSError("a"), OSError("b"))
        with self.assertRaises(TipaxNetworkError):
            client.get_tracking_by_codes(["T1"])
        self.assertEqual(len(self.transport.calls), 3)

    def test_a_rejected_call_is_not_retried(self):
        client = self.make(login_ok(), (404, body(["not found"])))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_tracking_by_codes(["T1"])
        self.assertEqual(ctx.exception.upstream_status, 404)
        self.assertEqual(len(self.transport.calls), 2)
# END_OF_FILE