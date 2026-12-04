from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_stock_variant, make_store_product

UNAUTHENTICATED = (401, 403)


def details(response):
    """The field errors of a 400 response."""
    return response.data["error"]["details"]


class SellerStockTestBase(TestCase):
    """A store with an owner, one warehouse and one sellable variant."""

    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)
        self.wh = make_warehouse(self.store, "Mine")
        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.owner)