"""Reads of the purchase invoice API: lists, one invoice, id lookups."""
from apps.catalog.models import ProductVariant
from apps.inventory.warehouses import selectors as warehouse_selectors
from apps.invoices import rules
from apps.invoices import selectors as invoice_selectors
from apps.parties import selectors as party_selectors


def list_invoices(store, **filters):
    """Purchase invoices of a store with their receipt, newest first."""
    rows = invoice_selectors.list_purchase_invoices(store, **filters)
    return rows.select_related("receipt")


def get_invoice(store, invoice_id):
    """One purchase invoice of the store, or None."""
    return invoice_selectors.get_store_invoice(
        store, invoice_id, kinds=(rules.KIND_PURCHASE,)
    )


def find_warehouse(store, warehouse_id):
    """A warehouse of the store, else a central one, else None."""
    return warehouse_selectors.get_store_warehouse(
        store, warehouse_id
    ) or warehouse_selectors.get_central_warehouse(warehouse_id)


def find_supplier(store, party_id):
    return party_selectors.get_party(
        store, party_id, role=party_selectors.ROLE_SUPPLIER
    )


def find_variants(variant_ids):
    """{id: variant} for the ids that exist."""
    return ProductVariant.objects.in_bulk(list(variant_ids))