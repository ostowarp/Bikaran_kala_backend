"""Shared setup of the sale invoice API tests."""
from apps.access.factories import add_member, make_store, make_user
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.tests.sale_create_base import SaleCreateBase

VIEW = "sales.sale.view"
CREATE = "sales.sale.create"
DISCOUNT = "sales.sale.discount.apply"
MISSING_ID = 999999999
LIST_KEYS = {
    "id",
    "kind",
    "number",
    "status",
    "issued_at",
    "warehouse_id",
    "party_id",
    "issuer_name",
    "counterparty_name",
    "counterparty_phone",
    "subtotal",
    "discount_total",
    "tax_total",
    "total",
    "note",
    "created_at",
}
INVOICE_KEYS = LIST_KEYS | {"lines"}
LINE_KEYS = {
    "position",
    "variant_id",
    "product_name",
    "variant_name",
    "sku",
    "barcode",
    "unit_name",
    "quantity",
    "unit_price",
    "discount_amount",
    "tax_percent",
    "tax_amount",
    "line_total",
    "warehouse_id",
    "warehouse_name",
}


def list_url(store_id):
    return f"/api/v1/stores/{store_id}/sale-invoices/"


def detail_url(store_id, invoice_id):
    return f"{list_url(store_id)}{invoice_id}/"


class SaleApiBase(SaleCreateBase):
    """A store with stock, users of every kind and a rival store."""

    def setUp(self):
        super().setUp()
        self.seller, _ = add_member(self.store, [VIEW, CREATE])
        self.discounter, _ = add_member(
            self.store, [VIEW, CREATE, DISCOUNT]
        )
        self.viewer, _ = add_member(self.store, [VIEW])
        self.no_perms, _ = add_member(self.store, [])
        self.outsider = make_user()
        self.other_owner, self.other_store = make_store()
        self.other_warehouse = make_warehouse(
            self.other_store, name="Rival"
        )
        self.other_variant = self.make_item(
            store=self.other_store, owner=self.other_owner
        )
        self.variant = self.make_sellable(price="100000", stock="100")

    def api_line(self, variant=None, quantity="2", **extra):
        variant = variant or self.variant
        return {"variant_id": variant.pk, "quantity": quantity, **extra}

    def payload(self, lines=None, **over):
        lines = [self.api_line()] if lines is None else lines
        return {"lines": lines, **over}

    def create(self, user=None, body=None):
        body = self.payload() if body is None else body
        return client_for(user or self.seller).post(
            list_url(self.store.pk), body, format="json"
        )

    def sell_via_api(self, user=None, **over):
        """Sell as the seller through the API; return the invoice id."""
        response = self.create(user, self.payload(**over))
        assert response.status_code == 201, response.data
        return response.data["id"]