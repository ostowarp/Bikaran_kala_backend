"""Tests of token expiry and of the urllib transport (mocked)."""

import io
import urllib.error
import urllib.request
from unittest import mock

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax import client as client_module
from apps.pricing.shipping.tipax.client import (
    clear_token_cache,
    urllib_transport,
)

from .base import (
    ClientTestBase,
    FakeClock,
    body,
    items_ok,
    login_ok,
)

URL = "https://x.example/a"


class TokenExpiryTests(ClientTestBase):
    def test_token_is_reused_before_the_renew_time(self):
        clock = FakeClock(1000.0)
        client = self.make(
            login_ok(), items_ok(), items_ok(), clock=clock
        )
        client.get_states()
        clock.now = 1000.0 + 35698
        client.get_cities()
        self.assertEqual(len(self.transport.calls), 3)

    def test_token_is_renewed_five_minutes_early(self):
        clock = FakeClock(1000.0)
        client = self.make(
            login_ok(),
            items_ok(),
            login_ok("tok-2"),
            items_ok(),
            clock=clock,
        )
        client.get_states()
        clock.now = 1000.0 + 35699
        client.get_cities()
        calls = self.transport.calls
        self.assertEqual(len(calls), 4)
        header = calls[3]["headers"]["Authorization"]
        self.assertEqual(header, "Bearer tok-2")

    def test_short_expires_in_means_login_every_time(self):
        clock = FakeClock(1000.0)
        client = self.make(
            login_ok(expires_in=100),
            items_ok(),
            login_ok("tok-2", expires_in=100),
            items_ok(),
            clock=clock,
        )
        client.get_states()
        client.get_cities()
        self.assertEqual(len(self.transport.calls), 4)

    def test_missing_expires_in_keeps_the_token(self):
        clock = FakeClock(1000.0)
        payload = {"data": {"access_token": "tok-1"}, "isSuccess": True}
        client = self.make(
            (200, body(payload)), items_ok(), items_ok(), clock=clock
        )
        client.get_states()
        clock.now = 1000.0 + 10**9
        client.get_cities()
        self.assertEqual(len(self.transport.calls), 3)

    def test_bad_expires_in_keeps_the_token(self):
        for value in ("abc", True, 0, -5, None):
            with self.subTest(value=value):
                clear_token_cache()
                clock = FakeClock(1000.0)
                client = self.make(
                    login_ok(expires_in=value),
                    items_ok(),
                    items_ok(),
                    clock=clock,
                )
                client.get_states()
                clock.now = 1000.0 + 10**9
                client.get_cities()
                self.assertEqual(len(self.transport.calls), 3)


def fake_response(status, data):
    response = mock.MagicMock()
    response.status = status
    response.read.return_value = data
    return response


class UrllibTransportTests(SimpleTestCase):
    def patch_opener(self):
        patcher = mock.patch.object(client_module, "_OPENER")
        opener = patcher.start()
        self.addCleanup(patcher.stop)
        return opener

    def test_success_returns_status_and_body(self):
        opener = self.patch_opener()
        response = fake_response(200, b"ok")
        opener.open.return_value.__enter__.return_value = response
        result = urllib_transport(
            "GET", URL, {"Authorization": "Bearer t"}, None, 5
        )
        self.assertEqual(result, (200, b"ok"))
        args, kwargs = opener.open.call_args
        request = args[0]
        self.assertEqual(request.full_url, URL)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("Authorization"), "Bearer t")
        self.assertEqual(kwargs["timeout"], 5)

    def test_body_and_method_are_sent(self):
        opener = self.patch_opener()
        response = fake_response(200, b"{}")
        opener.open.return_value.__enter__.return_value = response
        urllib_transport("POST", URL, {}, b"{}", 5)
        request = opener.open.call_args[0][0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b"{}")

    def test_http_error_returns_status_and_body(self):
        opener = self.patch_opener()
        opener.open.side_effect = urllib.error.HTTPError(
            URL, 400, "bad", {}, io.BytesIO(b"err")
        )
        result = urllib_transport("GET", URL, {}, None, 5)
        self.assertEqual(result, (400, b"err"))

    def test_url_error_is_an_os_error(self):
        opener = self.patch_opener()
        opener.open.side_effect = urllib.error.URLError("down")
        with self.assertRaises(OSError):
            urllib_transport("GET", URL, {}, None, 5)

    def test_redirect_handler_refuses_to_follow(self):
        handler = client_module._NoRedirect()
        result = handler.redirect_request(
            None, None, 301, "moved", {}, "https://evil.example/"
        )
        self.assertIsNone(result)

    def test_opener_uses_the_no_redirect_handler(self):
        kinds = [type(item) for item in client_module._OPENER.handlers]
        self.assertIn(client_module._NoRedirect, kinds)
        self.assertNotIn(urllib.request.HTTPRedirectHandler, kinds)