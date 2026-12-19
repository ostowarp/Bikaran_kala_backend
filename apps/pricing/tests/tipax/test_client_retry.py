"""Tests of 401 handling, network retries and error mapping."""

from apps.pricing.shipping.tipax.errors import (
    TipaxAuthError,
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from .base import (
    API_URL,
    TOKEN_URL,
    ClientTestBase,
    body,
    items_ok,
    login_ok,
)

STATES_URL = API_URL + "/api/OM/v4/States"
ONE_ITEM = [{"id": 1, "title": "x"}]


class UnauthorizedTests(ClientTestBase):
    def test_one_401_logs_in_again_and_retries(self):
        client = self.make(
            login_ok(),
            (401, b""),
            login_ok("tok-2"),
            items_ok(),
        )
        self.assertEqual(client.get_states(), ONE_ITEM)
        calls = self.transport.calls
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[2]["url"], TOKEN_URL)
        self.assertEqual(calls[3]["url"], STATES_URL)
        header = calls[3]["headers"]["Authorization"]
        self.assertEqual(header, "Bearer tok-2")

    def test_second_401_is_auth_error(self):
        client = self.make(
            login_ok(),
            (401, b""),
            login_ok("tok-2"),
            (401, b""),
        )
        with self.assertRaises(TipaxAuthError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.upstream_status, 401)
        self.assertEqual(len(self.transport.calls), 4)

    def test_token_is_hidden_in_second_401(self):
        client = self.make(
            login_ok(),
            (401, b""),
            login_ok("tok-2"),
            (401, b"expired tok-2"),
        )
        with self.assertRaises(TipaxAuthError) as ctx:
            client.get_states()
        message = ctx.exception.upstream_message
        self.assertNotIn("tok-2", message)
        self.assertEqual(message, "expired ***")

    def test_login_failure_after_401(self):
        client = self.make(
            login_ok(),
            (401, b""),
            (400, body({"message": "code 13"})),
        )
        with self.assertRaises(TipaxAuthError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.upstream_status, 400)
        self.assertEqual(len(self.transport.calls), 3)

    def test_new_token_is_kept_after_login_again(self):
        client = self.make(
            login_ok(),
            (401, b""),
            login_ok("tok-2"),
            items_ok(),
            items_ok(),
        )
        client.get_states()
        client.get_cities()
        calls = self.transport.calls
        self.assertEqual(len(calls), 5)
        urls = [call["url"] for call in calls]
        self.assertEqual(urls.count(TOKEN_URL), 2)
        header = calls[4]["headers"]["Authorization"]
        self.assertEqual(header, "Bearer tok-2")


class NetworkRetryTests(ClientTestBase):
    def test_read_is_retried_once(self):
        client = self.make(login_ok(), OSError("a"), items_ok())
        self.assertEqual(client.get_states(), ONE_ITEM)
        methods = [call["method"] for call in self.transport.calls]
        self.assertEqual(methods, ["POST", "GET", "GET"])

    def test_read_fails_after_two_network_errors(self):
        client = self.make(login_ok(), OSError("a"), OSError("b"))
        with self.assertRaises(TipaxNetworkError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.upstream_message, "OSError")
        self.assertEqual(len(self.transport.calls), 3)

    def test_timeout_is_a_network_error(self):
        client = self.make(login_ok(), TimeoutError(), TimeoutError())
        with self.assertRaises(TipaxNetworkError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.upstream_message, "TimeoutError")

    def test_post_is_not_retried(self):
        client = self.make(login_ok(), OSError("a"), items_ok())
        with self.assertRaises(TipaxNetworkError):
            client.request("POST", "/api/x", {"a": 1})
        calls = self.transport.calls
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["method"], "POST")
        self.assertEqual(calls[1]["data"], body({"a": 1}))
        content_type = calls[1]["headers"]["Content-Type"]
        self.assertEqual(content_type, "application/json")
        self.assertEqual(len(self.transport.steps), 1)

    def test_post_marked_idempotent_is_retried(self):
        client = self.make(login_ok(), OSError("a"), items_ok())
        result = client.request(
            "POST", "/api/x", {"a": 1}, idempotent=True
        )
        self.assertEqual(result, ONE_ITEM)
        self.assertEqual(len(self.transport.calls), 3)

    def test_get_marked_not_idempotent_is_not_retried(self):
        client = self.make(login_ok(), OSError("a"), items_ok())
        with self.assertRaises(TipaxNetworkError):
            client.request("GET", "/api/x", idempotent=False)
        self.assertEqual(len(self.transport.calls), 2)

    def test_login_is_retried_once(self):
        client = self.make(OSError("a"), login_ok(), items_ok())
        self.assertEqual(client.get_states(), ONE_ITEM)
        urls = [call["url"] for call in self.transport.calls]
        self.assertEqual(urls[:2], [TOKEN_URL, TOKEN_URL])
        self.assertEqual(len(urls), 3)

    def test_login_fails_after_two_network_errors(self):
        client = self.make(OSError("a"), OSError("b"))
        with self.assertRaises(TipaxNetworkError):
            client.get_states()
        self.assertEqual(len(self.transport.calls), 2)


class ErrorStatusTests(ClientTestBase):
    def test_4xx_array_of_strings_is_rejected(self):
        step = (400, body(["bad one", "bad two"]))
        client = self.make(login_ok(), step)
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        error = ctx.exception
        self.assertEqual(error.status_code, 502)
        self.assertEqual(error.upstream_status, 400)
        self.assertEqual(error.upstream_message, "bad one; bad two")
        self.assertEqual(len(self.transport.calls), 2)

    def test_5xx_is_rejected_and_not_retried(self):
        client = self.make(login_ok(), (500, b"boom"))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.upstream_status, 500)
        self.assertEqual(ctx.exception.upstream_message, "boom")
        self.assertEqual(len(self.transport.calls), 2)

    def test_aspnet_error_uses_title(self):
        payload = {
            "type": "https://tools.ietf.org/html/rfc7231",
            "title": "Unsupported Media Type",
            "status": 415,
        }
        client = self.make(login_ok(), (415, body(payload)))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        message = ctx.exception.upstream_message
        self.assertEqual(message, "Unsupported Media Type")

    def test_upstream_message_is_cut_to_300(self):
        client = self.make(login_ok(), (500, b"x" * 500))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        self.assertEqual(len(ctx.exception.upstream_message), 300)

    def test_token_is_hidden_in_rejected_error(self):
        step = (403, b"denied tok-abc-123")
        client = self.make(login_ok(), step)
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        message = ctx.exception.upstream_message
        self.assertNotIn("tok-abc-123", message)
        self.assertEqual(message, "denied ***")

    def test_upstream_text_is_not_in_api_detail(self):
        step = (400, body(["secret detail"]))
        client = self.make(login_ok(), step)
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_states()
        self.assertNotIn("secret detail", str(ctx.exception.detail))