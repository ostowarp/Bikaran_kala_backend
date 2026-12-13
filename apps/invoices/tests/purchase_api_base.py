"""Shared setup of the purchase invoice API tests."""
from django.test import TestCase

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import StoreProduct
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.parties.tests.base import make_party

VIEW = "purchases.purchase.view"
CREATE = "purchases.purchase.create"
RECEIVE = "purchases.purchase.receive"


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/purchase-invoices/"


def detail_url(store_id, invoice_id):
    return f"{list_url(store_id)}{invoice_id}/"


def receive_url(store_id, invoice_id):
    return f"{detail_url(store_id, invoice_id)}receive/"


class PurchaseApiBase(TestCase):
    """Store, warehouse, sellable variant, supplier and users of every kind."""

    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.warehouse = make_warehouse(cls.store, "Purchasing")
        cls.central = make_warehouse(None, "CentralPurchase")
        cls.supplier = make_party(cls.store, "Supplier A", is_supplier=True)
        cls.other_party = make_party(
            cls.store, "Customer X", is_customer=True
        )
        cls.inactive_supplier = make_party(
            cls.store,
            "Old Supplier",
            is_supplier=True,
            is_active=False,
        )

        product = make_product(
            created_by=cls.owner, store=cls.store, name="Widget"
        )
        cls.variant = make_variant(product, name="Large")
        StoreProduct.objects.create(
            store=cls.store, variant=cls.variant, created_by=cls.owner
        )

        other_owner, other_store = make_store()
        cls.other_owner = other_owner
        cls.other_store = other_store
        cls.other_warehouse = make_warehouse(other_store, "Other")
        other_product = make_product(
            created_by=other_owner, store=other_store, name="Rival"
        )
        cls.other_variant = make_variant(other_product, name="Small")
        StoreProduct.objects.create(
            store=other_store,
            variant=cls.other_variant,
            created_by=other_owner,
        )

        cls.keeper, _ = add_member(cls.store, [VIEW, RECEIVE])
        cls.buyer, _ = add_member(cls.store, [VIEW, CREATE])
        cls.viewer_only, _ = add_member(cls.store, [VIEW])
        cls.no_perms, _ = add_member(cls.store, [])

        cls.outsider = make_user()

    def body(self, **overrides):
        data = {
            "warehouse_id": self.warehouse.pk,
            "lines": [
                {
                    "variant_id": self.variant.pk,
                    "quantity": "3",
                    "unit_price": 100000,
                }
            ],
        }
        data.update(overrides)
        return data

    def create(self, user=None, body=None):
        return client_for(user or self.buyer).post(
            list_url(self.store.pk),
            body or self.body(),
            format="json",
        )

    def purchase_via_api(self):
        """Issue one purchase invoice as the buyer; return its id."""
        response = self.create()
        assert response.status_code == 201, response.data
        return response.data["id"]