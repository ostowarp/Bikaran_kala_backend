"""Read queries of the online checkout.

There is no permission check here. The buyer only has to be logged in,
and the service calls these functions.
"""
from django.db.models import OuterRef

from apps.catalog.models import ProductVariant, StoreProduct
from apps.discounts.price_queries import best_percent
from apps.inventory.models import StockItem
from apps.stores.models import Store


def find_variants(variant_ids):
    """The variants of these ids with their product, as {id: variant}."""
    return ProductVariant.objects.select_related("product").in_bulk(
        variant_ids
    )


def find_stores(store_ids):
    """The stores of these ids with their seller, as {id: store}."""
    return Store.objects.select_related("seller").in_bulk(store_ids)


def list_seller_stock(store_ids, variant_ids):
    """Goods of these sellers in every active warehouse, central too.

    Only the rows that have some stock are returned, in the order of
    warehouse_id, variant_id and owner. Nothing is locked.
    """
    return list(
        StockItem.objects.select_related("warehouse")
        .filter(
            owner_id__in=store_ids,
            variant_id__in=variant_ids,
            warehouse__is_active=True,
            quantity__gt=0,
        )
        .order_by("warehouse_id", "variant_id", "owner_id")
    )


def lock_seller_stock(store_ids, variant_ids):
    """Lock and read the rows that list_seller_stock returns.

    The order is the same for every order, so two orders at the same
    time lock the rows in the same order. Call it inside a transaction.
    """
    return list(
        StockItem.objects.select_for_update(of=("self",))
        .select_related("warehouse")
        .filter(
            owner_id__in=store_ids,
            variant_id__in=variant_ids,
            warehouse__is_active=True,
            quantity__gt=0,
        )
        .order_by("warehouse_id", "variant_id", "owner_id")
    )


def list_offline_offers(store_ids, variant_ids):
    """Pairs (store_id, variant_id) that a store does not sell online.

    Only store products that exist but are not offered in the
    marketplace are returned. A pair that does not exist is left out;
    the price step reports it.
    """
    return set(
        StoreProduct.objects.filter(
            store_id__in=store_ids,
            variant_id__in=variant_ids,
            online_enabled=False,
        ).values_list("store_id", "variant_id")
    )


def list_marketplace_percents(store_ids, variant_ids, at):
    """Percent of the best marketplace discount of each offer.

    Returns {(store_id, variant_id): percent}. Only the offers that
    have a discount at this moment are returned. Nothing is locked.
    """
    percent = best_percent(OuterRef("store_id"), OuterRef("pk"), at)
    rows = (
        StoreProduct.objects.filter(
            store_id__in=store_ids, variant_id__in=variant_ids
        )
        .annotate(percent=percent)
        .filter(percent__isnull=False)
        .values_list("store_id", "variant_id", "percent")
    )
    return {(store, variant): value for store, variant, value in rows}