"""Shared setup of the sale price tests."""
from decimal import Decimal

from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import PriceKind, StorePrice, StoreProduct
from apps.pricing.factories import (
    get_base_currency,
    make_currency,
    make_exchange_rate,
)


class SalePriceBase(TestCase):
    """One store with its owner, and helpers to make priced goods."""

    def setUp(self):
        self.owner, self.store = make_store()
        self.base = get_base_currency()

    def make_item(self, store=None, owner=None, **extra):
        """A variant sold by a store; extra goes to StoreProduct."""
        store = store or self.store
        owner = owner or self.owner
        product = make_product(
            created_by=owner, store=store, name=None, unit=None
        )
        variant = make_variant(product, name="")
        StoreProduct.objects.create(
            store=store, variant=variant, created_by=owner, **extra
        )
        return variant

    def set_price(
        self, variant, amount, kind=PriceKind.SALE, currency=None, store=None
    ):
        store_product = StoreProduct.objects.get(
            store=store or self.store, variant=variant
        )
        return StorePrice.objects.create(
            store_product=store_product,
            kind=kind,
            amount=Decimal(amount),
            currency=currency or self.base,
            updated_by=self.owner,
        )

    @staticmethod
    def foreign(rate="600123", **extra):
        """An active foreign currency with a rate already in force."""
        currency = make_currency(**extra)
        make_exchange_rate(currency, rate=Decimal(rate))
        return currency

    @staticmethod
    def row(variant, quantity="1", **extra):
        return {"variant": variant, "quantity": quantity, **extra}