"""Tipax client: contents, order registration and tracking. No network."""

import json

from apps.pricing.shipping.tipax.errors import (
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from .base import API_URL, TOKEN, ClientTestBase, body, login_ok

CONTENTS_URL = API_URL + "/api/OM/v4/PackingType/GetPackagingContents"
ORDER_URL = API_URL + "/api/OM/v4/OmOrder"
TRACKING_URL = API_URL + "/api/OM/v4/Tracking/BySecondaryTraceCode/"
CONTENTS = [{"id": 2, "packType": 1, "title": "x", "rate": 0.5}]
ORDER = {
    "packages": [{"serviceId": 3}],
    "secondaryTraceCode": "bk-7-12-1",
}
ANSWER = {
    "trackingCodesWithTitles": [{"trackingCode": "T1"}],
    "correlationId": "c-1",
}
FOUND = {"state": "found"}


def wrapped(data, ok=True):
    payload = {
        "data": data,
        "isSuccess": ok,
        "statusCode": "Success",
        "message": "",
    }
    return 200, body(payload)


def bearer(call):
    return call["headers"]["Authorization"]


class ContentsTests(ClientTestBase):
    def test_get_without_a_body(self):
        client = self.make(login_ok(), (200, body(CONTENTS)))
        self.assertEqual(client.get_packaging_contents(), CONTENTS)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(call["url"], CONTENTS_URL)
        self.assertIsNone(call["data"])
        self.assertEqual(bearer(call), "Bearer " + TOKEN)

    def test_list_inside_the_result_envelope(self):
        payload = {"totalCount": 1, "result": CONTENTS}
        client = self.make(login_ok(), (200, body(payload)))
        self.assertEqual(client.get_packaging_contents(), CONTENTS)

    def test_data_that_is_not_a_list(self):
        client = self.make(login_ok(), wrapped({"a": 1}))
        with self.assertRaises(TipaxBadResponseError):
            client.get_packaging_contents()

    def test_retried_once_after_a_network_failure(self):
        client = self.make(
            login_ok(), OSError("down"), (200, body(CONTENTS))
        )
        self.assertEqual(client.get_packaging_contents(), CONTENTS)
        self.assertEqual(len(self.transport.calls), 3)


class RegisterOrderTests(ClientTestBase):
    def test_posts_the_order_as_json(self):
        client = self.make(login_ok(), (200, body(ANSWER)))
        self.assertEqual(client.register_order(ORDER), ANSWER)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], ORDER_URL)
        self.assertEqual(json.loads(call["data"]), ORDER)
        self.assertEqual(
            call["headers"]["Content-Type"], "application/json"
        )
        self.assertEqual(bearer(call), "Bearer " + TOKEN)

    def test_answer_inside_the_envelope(self):
        client = self.make(login_ok(), wrapped(ANSWER))
        self.assertEqual(client.register_order(ORDER), ANSWER)

    def test_order_must_be_a_dict(self):
        client = self.make()
        for value in (None, [ORDER], "x"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    client.register_order(value)
        self.assertEqual(self.transport.calls, [])

    def test_no_retry_after_a_network_failure(self):
        client = self.make(login_ok(), OSError("down"))
        with self.assertRaises(TipaxNetworkError):
            client.register_order(ORDER)
        self.assertEqual(len(self.transport.calls), 2)

    def test_server_error_is_not_retried(self):
        client = self.make(login_ok(), (500, b"oops"))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.register_order(ORDER)
        self.assertEqual(ctx.exception.upstream_status, 500)
        self.assertEqual(len(self.transport.calls), 2)

    def test_client_error_keeps_the_messages(self):
        answer = (400, body(["bad city", "bad weight"]))
        client = self.make(login_ok(), answer)
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.register_order(ORDER)
        self.assertEqual(ctx.exception.upstream_status, 400)
        self.assertEqual(
            ctx.exception.upstream_message, "bad city; bad weight"
        )

    def test_rejected_flag(self):
        client = self.make(login_ok(), wrapped(None, ok=False))
        with self.assertRaises(TipaxRequestRejectedError):
            client.register_order(ORDER)

    def test_answer_that_is_a_list(self):
        client = self.make(login_ok(), wrapped([ANSWER]))
        with self.assertRaises(TipaxBadResponseError):
            client.register_order(ORDER)

    def test_answer_that_is_a_string(self):
        client = self.make(login_ok(), wrapped("x"))
        with self.assertRaises(TipaxBadResponseError):
            client.register_order(ORDER)

    def test_empty_answer(self):
        client = self.make(login_ok(), (200, b""))
        with self.assertRaises(TipaxBadResponseError):
            client.register_order(ORDER)

    def test_login_again_once_after_a_401(self):
        client = self.make(
            login_ok("t1"),
            (401, b""),
            login_ok("t2"),
            (200, body(ANSWER)),
        )
        self.assertEqual(client.register_order(ORDER), ANSWER)
        calls = self.transport.calls
        self.assertEqual(len(calls), 4)
        self.assertEqual(bearer(calls[1]), "Bearer t1")
        self.assertEqual(bearer(calls[3]), "Bearer t2")
        self.assertEqual(calls[3]["url"], ORDER_URL)
        self.assertEqual(calls[3]["data"], calls[1]["data"])


class TrackingTests(ClientTestBase):
    def test_post_to_the_code_path(self):
        client = self.make(login_ok(), (200, body(FOUND)))
        result = client.get_tracking_by_secondary("bk-7-12-1")
        self.assertEqual(result, FOUND)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], TRACKING_URL + "bk-7-12-1")
        self.assertIsNone(call["data"])
        self.assertNotIn("Content-Type", call["headers"])
        self.assertEqual(bearer(call), "Bearer " + TOKEN)

    def test_code_is_trimmed_and_quoted(self):
        client = self.make(
            login_ok(), (200, body(FOUND)), (200, body(FOUND))
        )
        client.get_tracking_by_secondary("  bk-1 ")
        client.get_tracking_by_secondary("a b/c")
        urls = [call["url"] for call in self.transport.calls[1:]]
        self.assertEqual(
            urls, [TRACKING_URL + "bk-1", TRACKING_URL + "a%20b%2Fc"]
        )

    def test_code_must_be_a_non_blank_string(self):
        client = self.make()
        for value in ("", "   ", None, 7):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    client.get_tracking_by_secondary(value)
        self.assertEqual(self.transport.calls, [])

    def test_retried_once_after_a_network_failure(self):
        client = self.make(
            login_ok(), OSError("down"), (200, body(FOUND))
        )
        result = client.get_tracking_by_secondary("bk-1")
        self.assertEqual(result, FOUND)
        first, second = self.transport.calls[1:]
        self.assertEqual(first["method"], "POST")
        self.assertEqual(second["method"], "POST")
        self.assertEqual(first["url"], second["url"])

    def test_gives_up_after_two_network_failures(self):
        client = self.make(login_ok(), OSError("a"), OSError("b"))
        with self.assertRaises(TipaxNetworkError):
            client.get_tracking_by_secondary("bk-1")
        self.assertEqual(len(self.transport.calls), 3)

    def test_empty_answer_is_none(self):
        client = self.make(login_ok(), (200, b""))
        self.assertIsNone(client.get_tracking_by_secondary("bk-1"))

    def test_unknown_code_is_rejected(self):
        client = self.make(login_ok(), (404, body(["not found"])))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_tracking_by_secondary("bk-1")
        self.assertEqual(ctx.exception.upstream_status, 404)
        self.assertEqual(len(self.transport.calls), 2)