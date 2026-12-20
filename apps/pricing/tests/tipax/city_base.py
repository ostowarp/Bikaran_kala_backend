"""Helpers for the tests of the Tipax city matching and report."""

import itertools

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.access.factories import make_store
from apps.inventory.models import Warehouse
from apps.pricing.models import TipaxCity, TipaxSettings, TipaxState
from apps.pricing.shipping.tipax.normalize import normalize_title
from apps.stores.models import Store

from .api_base import ApiMixin
from .base import API_URL
from .db_base import make_settings

TEHRAN = "\u062a\u0647\u0631\u0627\u0646"
FARS = "\u0641\u0627\u0631\u0633"
SHIRAZ = "\u0634\u06cc\u0631\u0627\u0632"
SHIRAZ_ARABIC = "\u0634\u064a\u0631\u0627\u0632"
STATE_PREFIX = "\u0627\u0633\u062a\u0627\u0646 "

_numbers = itertools.count(1)


def make_place_store(province, city):
    _, store = make_store()
    Store.objects.filter(pk=store.pk).update(province=province, city=city)
    return store


def make_place_warehouse(province, city, store=None):
    number = next(_numbers)
    return Warehouse.objects.create(
        store=store,
        name="Place %d" % number,
        province=province,
        city=city,
        address="Street %d" % number,
    )


class CityTestBase(TestCase):
    """A synced cache: Tehran (1) and Fars (2) with a few cities."""

    def setUp(self):
        super().setUp()
        make_settings()
        TipaxSettings.objects.filter(pk=1).update(
            synced_base_url=API_URL, synced_at=timezone.now()
        )
        self.add_state(1, TEHRAN)
        self.add_state(2, FARS)
        self.add_city(11, TEHRAN, 1)
        self.add_city(21, SHIRAZ, 2)
        self.add_city(22, TEHRAN, 2)
        self.add_city(30, "RW city", None)
        self.report_url = reverse("tipax-city-report")

    def add_state(self, tipax_id, title):
        return TipaxState.objects.create(
            tipax_id=tipax_id,
            title=title,
            search_title=normalize_title(title),
        )

    def add_city(self, tipax_id, title, state_id=None):
        return TipaxCity.objects.create(
            tipax_id=tipax_id,
            tipax_state_id=state_id,
            title=title,
            search_title=normalize_title(title),
        )


class CityApiBase(ApiMixin, CityTestBase):
    pass