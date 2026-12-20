"""Tipax client: the services list and the prices. No network."""

import json

from apps.pricing.shipping.tipax.errors import (
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from .base import API_URL, TOKEN, ClientTestBase, body, login_ok

SERVICES_URL = API_URL + "/api/OM/v4/Pricing/GetServicesList"
PRICING_URL = API_URL + "/api/OM/v4/Pricing"
PACKAGE = {
    "origin": {"cityId": 1262},
    "destination": {"cityId": 1565},
    "serviceId": 3,
    "paymentType": 10,
    "pickupType": 1,
    "distributionType": 1,
}
RATE = {"serviceId": 3, "finalPrice": 1000.0}
ROWS = [{"packNum": 1, "regularRate": RATE}]


def wrapped(data, ok=True):
    payload = {
        "data": data,
        "isSuccess": ok,
        "statusCode": "Success",
        "message": "",
    }
    return 200, body(payload)


class ServicesListTests(ClientTestBase):
    def test_post_without_a_body(self):
        items = [{"id": 3, "title": "x"}]
        client = self.make(login_ok(), wrapped(items))
        self.assertEqual(client.get_services_list(), items)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], SERVICES_URL)
        self.assertIsNone(call["data"])
        self.assertNotIn("Content-Type", call["headers"])
        self.assertEqual(
            call["headers"]["Authorization"], "Bearer " + TOKEN
        )

    def test_a_rejected_answer(self):
        client = self.make(login_ok(), wrapped(None, ok=False))
        with self.assertRaises(TipaxRequestRejectedError):
            client.get_services_list()

    def test_data_that_is_not_a_list(self):
        client = self.make(login_ok(), wrapped({"a": 1}))
        with self.assertRaises(TipaxBadResponseError):
            client.get_services_list()

    def test_server_error(self):
        client = self.make(login_ok(), (500, b"oops"))
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_services_list()
        self.assertEqual(ctx.exception.upstream_status, 500)

    def test_no_retry_after_a_network_failure(self):
        client = self.make(login_ok(), OSError("down"))
        with self.assertRaises(TipaxNetworkError):
            client.get_services_list()
        self.assertEqual(len(self.transport.calls), 2)


class PricesTests(ClientTestBase):
    def test_body_and_headers(self):
        client = self.make(login_ok(), (200, body(ROWS)))
        self.assertEqual(client.get_prices([PACKAGE]), ROWS)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], PRICING_URL)
        self.assertEqual(
            json.loads(call["data"]), {"packageInputs": [PACKAGE]}
        )
        self.assertEqual(
            call["headers"]["Content-Type"], "application/json"
        )
        self.assertEqual(
            call["headers"]["Authorization"], "Bearer " + TOKEN
        )

    def test_rejected_with_a_list_of_texts(self):
        answer = (400, body(["bad one", "bad two"]))
        client = self.make(login_ok(), answer)
        with self.assertRaises(TipaxRequestRejectedError) as ctx:
            client.get_prices([PACKAGE])
        self.assertEqual(ctx.exception.upstream_status, 400)
        self.assertEqual(ctx.exception.upstream_message, "bad one; bad two")

    def test_server_error(self):
        client = self.make(login_ok(), (500, b"oops"))
        with self.assertRaises(TipaxRequestRejectedError):
            client.get_prices([PACKAGE])

    def test_answer_that_is_not_a_list(self):
        client = self.make(login_ok(), (200, body({"a": 1})))
        with self.assertRaises(TipaxBadResponseError):
            client.get_prices([PACKAGE])

    def test_rows_that_are_not_objects(self):
        client = self.make(login_ok(), (200, body(["x"])))
        with self.assertRaises(TipaxBadResponseError):
            client.get_prices([PACKAGE])

    def test_no_retry_after_a_network_failure(self):
        client = self.make(login_ok(), OSError("down"))
        with self.assertRaises(TipaxNetworkError):
            client.get_prices([PACKAGE])
        self.assertEqual(len(self.transport.calls), 2)