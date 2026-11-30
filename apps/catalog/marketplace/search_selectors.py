from django.db.models import Case, Count, IntegerField, Q, Value, When

from apps.catalog.common.text import split_search_terms
from apps.catalog.models import CatalogProduct

from .ordering import apply_listing_order
from .selectors import list_marketplace_products
from .store_selectors import list_marketplace_stores

PREVIEW_SIZE = 5
MIN_SEARCH_LENGTH = 2


def _empty_result():
    return {
        "products": [],
        "total_products": 0,
        "stores": [],
        "total_stores": 0,
        "categories": [],
    }


def _name_match_rank(terms):
    """۰ اگر همهٔ کلمه‌ها در نام کالا باشند، وگرنه ۱ (برای ترتیب)."""
    condition = Q()
    for term in terms:
        condition &= Q(name__icontains=term) | Q(english_name__icontains=term)
    return Case(
        When(condition, then=Value(0)),
        default=Value(1),
        output_field=IntegerField(),
    )


def _category_suggestions(matched):
    """دسته‌هایی که بیشترین کالای منطبق را دارند (حداکثر PREVIEW_SIZE)."""
    rows = (
        CatalogProduct.objects.filter(
            pk__in=matched.values("pk"), category__isnull=False
        )
        .order_by()
        .values("category_id", "category__name")
        .annotate(product_count=Count("pk"))
        .order_by("-product_count", "category__name", "category_id")[:PREVIEW_SIZE]
    )
    return [
        {
            "id": row["category_id"],
            "name": row["category__name"],
            "product_count": row["product_count"],
        }
        for row in rows
    ]


def search_marketplace(search):
    """پیش‌نمایش جستجو: کالاها، فروشگاه‌ها و دسته‌های پیشنهادی."""
    terms = split_search_terms(search)
    if len("".join(terms)) < MIN_SEARCH_LENGTH:
        return _empty_result()

    matched = list_marketplace_products(search=search)
    products = (
        apply_listing_order(matched, "newest")
        .annotate(name_rank=_name_match_rank(terms))
        .order_by("name_rank", "-created_at", "id")[:PREVIEW_SIZE]
    )
    stores = list_marketplace_stores(search=search, sort="most_products")
    return {
        "products": list(products),
        "total_products": matched.count(),
        "stores": list(stores[:PREVIEW_SIZE]),
        "total_stores": stores.count(),
        "categories": _category_suggestions(matched),
    }
