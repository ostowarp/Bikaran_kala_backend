from django.db.models import Count

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import StoreCategory


def list_store_categories(store, *, is_active=None):
    """دسته‌های یک فروشگاه به‌صورت فهرست تخت، با product_count (اتصال مستقیم)."""
    queryset = (
        StoreCategory.objects.filter(store=store)
        .annotate(product_count=Count("product_links"))
        .order_by("sort_order", "id")
    )
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset


def get_store_category(store, category_id):
    category = (
        list_store_categories(store).filter(pk=category_id).first()
    )
    if category is None:
        raise CatalogItemNotFoundError("دستهٔ فروشگاه پیدا نشد.")
    return category


def category_depths(store):
    """عمق هر دستهٔ فروشگاه با یک کوئری: {شناسه: عمق} (ریشه = ۱)."""
    parents = dict(
        StoreCategory.objects.filter(store=store).values_list("pk", "parent_id")
    )
    depths = {}
    for pk, parent_id in parents.items():
        depth = 1
        node = parent_id
        while node is not None:
            depth += 1
            node = parents.get(node)
        depths[pk] = depth
    return depths


def category_with_descendant_ids(store, category):
    """شناسهٔ خود دسته و همهٔ زیرشاخه‌هایش (برای فیلتر فهرست کالا)."""
    result = [category.pk]
    level = [category.pk]
    while level:
        level = list(
            StoreCategory.objects.filter(store=store, parent_id__in=level).values_list(
                "pk", flat=True
            )
        )
        result.extend(level)
    return result


def get_store_categories(store, category_ids):
    """چند دستهٔ این فروشگاه با ترتیب ورودی و بدون تکرار.

    اگر حتی یکی ناموجود یا مال فروشگاه دیگر باشد، خطای «پیدا نشد» می‌دهد.
    """
    unique = list(dict.fromkeys(category_ids))
    found = {
        item.pk: item
        for item in StoreCategory.objects.filter(store=store, pk__in=unique)
    }
    if len(found) != len(unique):
        raise CatalogItemNotFoundError("دستهٔ فروشگاه پیدا نشد.")
    return [found[pk] for pk in unique]