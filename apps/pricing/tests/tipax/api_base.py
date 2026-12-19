"""Helpers for the Tipax admin API tests."""

from django.test import TestCase
from django.urls import reverse

from apps.access.factories import make_user
from apps.catalog.factories import client_for, make_staff

from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME

VIEW = "platform.settings.setting.view"
MANAGE = "platform.settings.shipping.manage"
OTHER_URL = "https://other.example.com"
NEW_PASSWORD = "another-secret-value"
SETTINGS_KEYS = {
    "token_url",
    "api_base_url",
    "username",
    "has_password",
    "synced_base_url",
    "synced_at",
    "cache_is_current",
}


def good_body(**changes):
    body = {
        "token_url": TOKEN_URL,
        "api_base_url": API_URL,
        "username": USERNAME,
        "password": PASSWORD,
    }
    body.update(changes)
    return body


def body_without(*names, **changes):
    body = good_body(**changes)
    for name in names:
        del body[name]
    return body


class ApiMixin:
    """Users and urls. Put it before the TestCase class."""

    def setUp(self):
        super().setUp()
        self.settings_url = reverse("tipax-settings")
        self.sync_url = reverse("tipax-sync")
        self.admin_user = make_staff([MANAGE])
        self.admin = client_for(self.admin_user)
        self.viewer = client_for(make_staff([VIEW]))
        self.nobody = client_for(make_user())

    def put_settings(self, body=None, client=None):
        client = client or self.admin
        body = good_body() if body is None else body
        return client.put(self.settings_url, body, format="json")


class ApiTestBase(ApiMixin, TestCase):
    pass