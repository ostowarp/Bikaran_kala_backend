"""Tipax client: cancel a parcel. No network."""

from apps.pricing.shipping.tipax.errors import (
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from .base import API_URL, TOKEN, ClientTestBase, body, login_ok

CANCEL_URL = API_URL + "/api/OM/v4/Parcels/Cancel/"


class CancelParcelTests(ClientTestBase):
    def test_put_to_the_code_path_without_a_body(self):
        client = self.make(login_ok(), (200, b"cancelled"))
        result = client.cancel_parcel("ba800198159ir")
        self.assertEqual(result, b"cancelled")
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "PUT")
        self.assertEqual(call["url"], CANCEL_URL + "ba800198159ir")
        self.assertIsNone(call["data"])
        headers = call["headers"]
        self.assertNotIn("Content-Type", headers)
        self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)

    def test_code_is_trimmed_and_quoted(self):
        client = self.make(
            login_ok(), (200, b"ok"), (200, b"ok")
        )
        client.cancel_parcel("  T1 ")
        client.cancel_parcel("a b/c")
        urls = [call["url"] for call in self.transport.calls[1:]]
        self.assertEqual(
            urls, [CANCEL_URL + "T1", CANCEL_URL + "a%20b%2Fc"]
        )

    def test_code_must_be_a_non_blank_string(self):
        client = self.make()
        for value in ("", "   ", None, 7, ["T1"]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    client.cancel_parcel(value)
        self.assertEqual(self.transport.calls, [])

    def test_any_2xx_status_counts(self):
        client = self.make(
            login_ok(),
            (200, b"x"),
            (201, b"x"),
            (202, b"x"),
            (204, b""),
        )
        for _ in range(4):
            self.assertIn(client.cancel_parcel("T1"), (b"x", b""))
        self.assertEqual(len(self.transport.calls), 5)

    def test_the_body_is_returned_unparsed(self):
        bodies = [
            b"",
            b"ok",
            body("ok"),
            body([1]),
            body(None),
            body({"a": 1}),
            body({"isSuccess": True}),
            b"\xff\xfe",
        ]
        steps = [(200, item) for item in bodies]
        client = self.make(login_ok(), *steps)
        for item in bodies:
            with self.subTest(item=item):
                self.assertEqual(client.cancel_parcel("T1"), item)

    def test_a_success_flag_of_false_is_rejected(self):
        payload = {"isSuccess": False, "message": "no"}
        client = self.make(login_ok(), (200, body(payload)))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.cancel_parcel("T1")
        self.assertEqual(ctx.exception.upstream_status, 200)

    def test_a_rejected_call_is_not_retried(self):
        client = self.make(
            login_ok(),
            (404, body(["not found"])),
            (500, body(["boom"])),
        )
        for status in (404, 500):
            with self.subTest(status=status):
                with self.assertRaises(TipaxRequestRejectedError) as ctx:
                    client.cancel_parcel("T1")
                self.assertEqual(ctx.exception.upstream_status, status)
        self.assertEqual(len(self.transport.calls), 3)

    def test_a_network_failure_is_never_retried(self):
        client = self.make(login_ok(), OSError("down"))
        with self.assertRaises(TipaxNetworkError):
            client.cancel_parcel("T1")
        self.assertEqual(len(self.transport.calls), 2)

    def test_an_expired_token_is_renewed_once(self):
        client = self.make(
            login_ok(), (401, b""), login_ok("tok-2"), (200, b"ok")
        )
        self.assertEqual(client.cancel_parcel("T1"), b"ok")
        self.assertEqual(len(self.transport.calls), 4)
        last = self.transport.calls[3]
        self.assertEqual(last["method"], "PUT")
        self.assertEqual(
            last["headers"]["Authorization"], "Bearer tok-2"
        )
# END_OF_FILE