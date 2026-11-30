from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from apps.catalog.common.text import split_search_terms
from apps.catalog.exceptions import CatalogValidationError
from apps.sellers.models import SellerStatus
from apps.stores.models import Store, StoreStatus

from .selectors import (
    category_with_descendant_ids,
    list_marketplace_products,
    visible_offers,
)

DEFAULT_STORE_SORT = "newest"
STORE_SORTS = {
    "newest": ("-created_at", "-id"),
    "most_products": ("-product_count", "-created_at", "-id"),
    "name": ("name", "id"),
}


def parse_store_sort(value):
    """sort نامعتبر ⇒ ۴۰۰. خالی ⇒ newest."""
    if value is None or value == "":
        return DEFAULT_STORE_SORT
    if value not in STORE_SORTS:
        raise CatalogValidationError(
            "مقدار «sort» باید یکی از newest، most_products یا name باشد."
        )
    return value


def list_marketplace_stores(
    *,
    business_category_id=None,
    category_id=None,
    brand_id=None,
    search=None,
    sort=DEFAULT_STORE_SORT,
):
    """فروشگاه‌های فعالی که حداقل یک کالا در صفحهٔ بازارگاه دارند.

    product_count: تعداد کالاهای متفاوتی از این فروشگاه که همین الان
    در list_marketplace_products دیده می‌شوند.
    """
    category_ids = None
    if category_id is not None:
        category_ids = category_with_descendant_ids(category_id)

    listed_products = list_marketplace_products(
        category_ids=category_ids, brand_id=brand_id
    ).values("pk")
    product_totals = (
        visible_offers()
        .filter(store_id=OuterRef("pk"), variant__product_id__in=listed_products)
        .order_by()
        .values("store_id")
        .annotate(total=Count("variant__product_id", distinct=True))
        .values("total")
    )
    queryset = (
        Store.objects.filter(
            status=StoreStatus.ACTIVE, seller__status=SellerStatus.ACTIVE
        )
        .annotate(
            product_count=Coalesce(
                Subquery(product_totals, output_field=IntegerField()), 0
            )
        )
        .filter(product_count__gt=0)
        .select_related("business_category")
    )
    if business_category_id is not None:
        queryset = queryset.filter(business_category_id=business_category_id)
    terms = split_search_terms(search)
    if terms:
        condition = Q()
        for term in terms:
            condition &= Q(name__icontains=term)
        queryset = queryset.filter(condition)
    return queryset.order_by(*STORE_SORTS[sort])

def list_store_business_category_options(*, category_id=None, brand_id=None):
    """دسته‌های فعالیت فعال که فروشگاه قابل نمایش دارند، همراه با تعداد فروشگاه.

    شمارش از همان list_marketplace_stores می‌آید؛ پس category_id و brand_id
    مثل لیست فروشگاه‌ها عمل می‌کنند.
    """
    stores = list_marketplace_stores(category_id=category_id, brand_id=brand_id)
    rows = (
        Store.objects.filter(
            pk__in=stores.values("pk"),
            business_category__isnull=False,
            business_category__is_active=True,
        )
        .order_by()
        .values(
            "business_category_id",
            "business_category__name",
            "business_category__sort_order",
        )
        .annotate(store_count=Count("pk"))
        .order_by(
            "business_category__sort_order",
            "business_category__name",
            "business_category_id",
        )
    )
    return [
        {
            "id": row["business_category_id"],
            "name": row["business_category__name"],
            "store_count": row["store_count"],
        }
        for row in rows
    ]
