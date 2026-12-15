"""Read queries of the sale invoices.

There is no permission check here. The view checks the permission first
and the service calls these functions.
"""
from django.db.models import Prefetch

from apps.catalog.models import (
    PriceKind,
    ProductVariant,
    StorePrice,
    StoreProduct,
)
from apps.inventory.models import StockItem
from apps.inventory.warehouses import selectors as warehouse_selectors
from apps.invoices import rules
from apps.invoices import selectors as invoice_selectors
from apps.parties import selectors as party_selectors
from apps.pricing.models import StorePricingSettings


def sale_offers(store, variant_ids):
    """Store product and sale price of each variant, in 2 queries.

    Returns {variant_id: (store_product, price)}. The price is None when
    the store product has no sale price. A variant that the store does
    not sell is not in the result. Other kinds of price (purchase and
    wholesale) are never read.
    """
    sale_prices = Prefetch(
        "prices",
        queryset=StorePrice.objects.filter(
            kind=PriceKind.SALE
        ).select_related("currency"),
        to_attr="sale_prices",
    )
    rows = StoreProduct.objects.filter(
        store=store, variant_id__in=variant_ids
    ).prefetch_related(sale_prices)
    offers = {}
    for row in rows:
        price = row.sale_prices[0] if row.sale_prices else None
        offers[row.variant_id] = (row, price)
    return offers


def store_rounding_unit(store):
    """Rounding unit of the store; the default when it has no settings."""
    unit = (
        StorePricingSettings.objects.filter(store=store)
        .values_list("rounding_unit", flat=True)
        .first()
    )
    if unit is None:
        return StorePricingSettings().rounding_unit
    return unit


def find_warehouse(store, warehouse_id):
    """A warehouse of this store; None for the central or another store."""
    return warehouse_selectors.get_store_warehouse(store, warehouse_id)


def find_warehouses(store, warehouse_ids):
    """The warehouses of this store with these ids, as {id: warehouse}."""
    return warehouse_selectors.list_store_warehouses(store).in_bulk(
        warehouse_ids
    )


def lock_store_stock(store, variant_ids):
    """Lock and read the stock of the store in its active warehouses.

    Only the rows that have some stock are returned, in the order of
    warehouse_id and variant_id. Call it inside a transaction.
    """
    return list(
        StockItem.objects.select_for_update(of=("self",))
        .select_related("warehouse")
        .filter(
            owner=store,
            variant_id__in=variant_ids,
            warehouse__store=store,
            warehouse__is_active=True,
            quantity__gt=0,
        )
        .order_by("warehouse_id", "variant_id")
    )


def find_customer(store, party_id):
    """A customer of this store; None for any other party."""
    return party_selectors.get_party(
        store, party_id, role=party_selectors.ROLE_CUSTOMER
    )


def find_variants(variant_ids):
    """The variants of these ids in 1 query, as {id: variant}."""
    return ProductVariant.objects.in_bulk(variant_ids)


def list_invoices(store, **filters):
    """Sale invoices of the store (not POS), newest first."""
    return invoice_selectors.list_sale_invoices(
        store, kinds=(rules.KIND_SALE,), **filters
    )


def get_invoice(store, invoice_id):
    """One sale invoice of the store, or None."""
    return invoice_selectors.get_store_invoice(
        store, invoice_id, kinds=(rules.KIND_SALE,)
    )