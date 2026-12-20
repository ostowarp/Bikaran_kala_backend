"""Tests of login, token reuse and response formats of TipaxClient."""

import json

from apps.pricing.shipping.tipax.client import TipaxClient
from apps.pricing.shipping.tipax.errors import (
    TipaxAuthError,
    TipaxBadResponseError,
    TipaxNotConfiguredError,
    TipaxRequestRejectedError,
)

from .base import (
    API_URL,
    PASSWORD,
    TOKEN,
    TOKEN_URL,
    USERNAME,
    ClientTestBase,
    FakeTransport,
    body,
    items_ok,
    login_ok,
)

STATES_URL = API_URL + "/api/OM/v4/States"
CITIES_URL = API_URL + "/api/OM/v4/Cities"


class LoginAndReuseTests(ClientTestBase):
    def test_first_call_logs_in_then_reads(self):
        client = self.make(login_ok(), items_ok())
        result = client.get_states()
        self.assertEqual(result, [{"id": 1, "title": "x"}])
        first, second = self.transport.calls
        self.assertEqual(first["method"], "POST")
        self.assertEqual(first["url"], TOKEN_URL)
        sent = json.loads(first["data"])
        self.assertEqual(sent["username"], USERNAME)
        self.assertEqual(sent["password"], PASSWORD)
        self.assertEqual(sent["grant_type"], "password")
        self.assertEqual(second["method"], "GET")
        self.assertEqual(second["url"], STATES_URL)
        self.assertEqual(second["timeout"], 30)
        expected = "Bearer " + TOKEN
        self.assertEqual(second["headers"]["Authorization"], expected)

    def test_token_is_reused(self):
        client = self.make(login_ok(), items_ok(), items_ok())
        client.get_states()
        client.get_cities()
        urls = [call["url"] for call in self.transport.calls]
        self.assertEqual(len(urls), 3)
        self.assertEqual(urls.count(TOKEN_URL), 1)
        self.assertEqual(urls[-1], CITIES_URL)

    def test_second_client_with_same_account_reuses_token(self):
        self.make(login_ok(), items_ok()).get_states()
        other = self.make(items_ok())
        other.get_states()
        self.assertEqual(len(self.transport.calls), 1)

    def test_other_password_means_new_login(self):
        self.make(login_ok(), items_ok()).get_states()
        other = self.make(
            login_ok("tok-2"), items_ok(), password="other-pass"
        )
        other.get_states()
        self.assertEqual(len(self.transport.calls), 2)
        sent = json.loads(self.transport.calls[0]["data"])
        self.assertEqual(sent["password"], "other-pass")

    def test_trailing_slash_in_base_url_is_ignored(self):
        transport = FakeTransport(login_ok(), items_ok())
        client = TipaxClient(
            TOKEN_URL,
            API_URL + "/",
            USERNAME,
            PASSWORD,
            transport=transport,
        )
        client.get_states()
        self.assertEqual(transport.calls[1]["url"], STATES_URL)

    def test_password_goes_only_to_token_url(self):
        client = self.make(login_ok(), items_ok())
        client.get_states()
        login, read = self.transport.calls
        self.assertNotIn("Authorization", login["headers"])
        self.assertNotIn(PASSWORD, repr(read))

    def test_repr_has_no_secret(self):
        client = self.make()
        self.assertNotIn(PASSWORD, repr(client))


class ResponseFormatTests(ClientTestBase):
    def read(self, step):
        return self.make(login_ok(), step).get_states()

    def test_plain_array(self):
        self.assertEqual(self.read(items_ok([{"id": 5}])), [{"id": 5}])

    def test_wrapped_in_data(self):
        payload = {
            "data": [{"id": 6}],
            "isSuccess": True,
            "statusCode": "Success",
            "message": "",
        }
        self.assertEqual(self.read((200, body(payload))), [{"id": 6}])

    def test_total_count_and_result(self):
        payload = {"totalCount": 1, "result": [{"id": 7}]}
        self.assertEqual(self.read((200, body(payload))), [{"id": 7}])

    def test_is_success_false_is_rejected(self):
        payload = {
            "data": None,
            "isSuccess": False,
            "statusCode": 4,
            "message": "no",
        }
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            self.read((200, body(payload)))
        self.assertEqual(ctx.exception.upstream_message, "no")

    def test_object_instead_of_list_is_bad_response(self):
        with self.assertRaises(TipaxBadResponseError):
            self.read((200, body({"id": 1})))

    def test_empty_body_is_bad_response(self):
        with self.assertRaises(TipaxBadResponseError):
            self.read((200, b""))

    def test_text_body_is_bad_response(self):
        with self.assertRaises(TipaxBadResponseError):
            self.read((200, b"<html>"))

    def test_list_of_non_objects_is_bad_response(self):
        with self.assertRaises(TipaxBadResponseError):
            self.read((200, body([1, 2])))


class LoginFailureTests(ClientTestBase):
    def test_wrong_password_is_auth_error(self):
        payload = {"statusCode": 2, "message": "code 13"}
        client = self.make((400, body(payload)))
        with self.assertRaises(TipaxAuthError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.status_code, 502)
        self.assertEqual(ctx.exception.upstream_status, 400)
        self.assertEqual(ctx.exception.upstream_message, "code 13")
        self.assertEqual(len(self.transport.calls), 1)

    def test_server_error_on_login_is_bad_response(self):
        client = self.make((500, b"oops"))
        with self.assertRaises(TipaxBadResponseError) as ctx:
            client.get_states()
        self.assertEqual(ctx.exception.upstream_status, 500)

    def test_login_without_token_is_bad_response(self):
        payload = {"data": {}, "isSuccess": True}
        client = self.make((200, body(payload)))
        with self.assertRaises(TipaxBadResponseError):
            client.get_states()

    def test_login_answer_that_is_not_json(self):
        client = self.make((200, b"nope"))
        with self.assertRaises(TipaxBadResponseError):
            client.get_states()

    def test_password_is_hidden_in_error(self):
        payload = {"message": "bad " + PASSWORD}
        client = self.make((400, body(payload)))
        with self.assertRaises(TipaxAuthError) as ctx:
            client.get_states()
        error = ctx.exception
        self.assertNotIn(PASSWORD, error.upstream_message)
        self.assertIn("***", error.upstream_message)
        self.assertNotIn(PASSWORD, str(error.detail))


class NotConfiguredTests(ClientTestBase):
    def build(self, **changes):
        args = {
            "token_url": TOKEN_URL,
            "api_base_url": API_URL,
            "username": USERNAME,
            "password": PASSWORD,
        }
        args.update(changes)
        return TipaxClient(**args, transport=FakeTransport())

    def test_missing_or_unsafe_values_are_refused(self):
        cases = [
            {"username": ""},
            {"password": ""},
            {"token_url": ""},
            {"api_base_url": ""},
            {"token_url": "http://token.example/Token"},
            {"api_base_url": "http://api.example"},
            {"token_url": "https:///Token"},
            {"token_url": "ftp://token.example/Token"},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(TipaxNotConfiguredError):
                    self.build(**changes)

    def test_not_configured_is_503(self):
        with self.assertRaises(TipaxNotConfiguredError) as ctx:
            self.build(username="")
        self.assertEqual(ctx.exception.status_code, 503)