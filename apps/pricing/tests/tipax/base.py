"""Shared helpers for the Tipax client tests. No network is used."""

import json

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax.client import (
    TipaxClient,
    clear_token_cache,
)

TOKEN_URL = "https://token.example/Token"
API_URL = "https://api.example"
USERNAME = "user1"
PASSWORD = "secret-pass-1"
TOKEN = "tok-abc-123"


def body(payload):
    return json.dumps(payload).encode("utf-8")


def login_ok(token=TOKEN, expires_in=35999):
    payload = {
        "data": {
            "access_token": token,
            "refresh_token": "refresh-1",
            "token_type": "bearer",
            "expires_in": expires_in,
        },
        "isSuccess": True,
        "statusCode": "Success",
        "message": "",
    }
    return 200, body(payload)


def items_ok(items=None):
    if items is None:
        items = [{"id": 1, "title": "x"}]
    return 200, body(items)


class FakeTransport:
    """Gives the prepared answers one by one and records every call.

    A step that is an exception is raised instead of returned.
    """

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = []

    def __call__(self, method, url, headers, data, timeout):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "data": data,
                "timeout": timeout,
            }
        )
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class ClientTestBase(SimpleTestCase):
    def setUp(self):
        clear_token_cache()
        self.addCleanup(clear_token_cache)

    def make(self, *steps, clock=None, password=PASSWORD):
        self.transport = FakeTransport(*steps)
        return TipaxClient(
            TOKEN_URL,
            API_URL,
            USERNAME,
            password,
            transport=self.transport,
            clock=clock,
        )