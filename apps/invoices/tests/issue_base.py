"""Shared setup of the invoice issue tests."""
from decimal import Decimal

from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import StoreProduct
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules, services
from apps.pricing.factories import make_tax_class, make_tax_rate


class IssueBase(TestCase):
    """One store with its owner and one warehouse."""

    def setUp(self):
        self.owner, self.store = make_store()
        self.actor = self.owner
        self.warehouse = make_warehouse(self.store)

    def tax_class(self, in_store="10", online=None, store=None):
        """A tax class with one rate that is already in force."""
        tax_class = make_tax_class(store or self.store)
        make_tax_rate(
            tax_class,
            rate_percent_in_store=Decimal(in_store),
            rate_percent_online=None if online is None else Decimal(online),
        )
        return tax_class

    def make_item(
        self,
        store=None,
        unit=None,
        tax_class=None,
        name=None,
        variant_name="",
        **extra,
    ):
        """A variant sold by a store; extra goes to StoreProduct."""
        store = store or self.store
        product = make_product(
            created_by=self.actor, store=store, name=name, unit=unit
        )
        variant = make_variant(product, name=variant_name)
        StoreProduct.objects.create(
            store=store,
            variant=variant,
            created_by=self.actor,
            tax_class=tax_class,
            **extra,
        )
        return variant

    @staticmethod
    def line(variant, quantity=1, unit_price=100000, **extra):
        return {
            "variant": variant,
            "quantity": quantity,
            "unit_price": unit_price,
            **extra,
        }

    def issue(self, lines, kind=rules.KIND_SALE, **extra):
        values = {
            "actor": self.actor,
            "kind": kind,
            "store": self.store,
            "lines": lines,
        }
        warehouse = extra.pop("warehouse", self.warehouse)
        if kind == rules.KIND_PURCHASE:
            values["warehouse"] = warehouse
        elif isinstance(lines, (list, tuple)):
            values["lines"] = [
                {"warehouse": warehouse, **row}
                if isinstance(row, dict)
                else row
                for row in lines
            ]
        values.update(extra)
        return services.issue_invoice(**values)