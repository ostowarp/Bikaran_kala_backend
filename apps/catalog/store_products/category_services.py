from django.db import IntegrityError, transaction

from apps.catalog.common.service_helpers import (
    _apply_changes,
    _check_changes,
    _require_text,
)
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import StoreCategory, StoreProduct, StoreProductCategory
from apps.core.audit import log_event

NAME_MAX = 100
STORE_CATEGORY_EDITABLE = {"name", "parent", "sort_order", "is_active"}
STORE_CATEGORY_IMMUTABLE = {"store"}


def _clean_name(name):
    return _require_text(name, "نام دسته", NAME_MAX)


def _check_sort_order(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CatalogValidationError("ترتیب نمایش باید عدد صحیح صفر یا بیشتر باشد.")


def _check_same_store(store, category):
    if category.store_id != store.pk:
        raise CatalogItemNotFoundError("دستهٔ فروشگاه پیدا نشد.")


def _depth(category):
    """عمق دسته: ریشه = ۱."""
    depth = 1
    node = category.parent
    while node is not None:
        depth += 1
        node = node.parent
    return depth


def _subtree_height(category):
    """ارتفاع شاخهٔ زیر دسته (خود دسته هم شمرده می‌شود؛ برگ = ۱)."""
    height = 1
    level = [category.pk]
    while True:
        level = list(
            StoreCategory.objects.filter(parent_id__in=level).values_list(
                "pk", flat=True
            )
        )
        if not level:
            return height
        height += 1
        if height > StoreCategory.MAX_DEPTH + 1:
            return height


def _check_parent(store, parent, *, category=None):
    if parent is None:
        return
    _check_same_store(store, parent)
    if category is not None:
        node = parent
        while node is not None:
            if node.pk == category.pk:
                raise CatalogValidationError(
                    "دسته نمی‌تواند زیرمجموعهٔ خودش یا زیرشاخه‌هایش باشد."
                )
            node = node.parent
    own_height = _subtree_height(category) if category is not None else 1
    if _depth(parent) + own_height > StoreCategory.MAX_DEPTH:
        raise CatalogValidationError(
            f"دسته‌بندی حداکثر {StoreCategory.MAX_DEPTH} سطح می‌تواند داشته باشد."
        )


def _check_sibling_name(store, name, parent, *, exclude_pk=None):
    clash = StoreCategory.objects.filter(store=store, parent=parent, name=name)
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise CatalogValidationError("در این سطح، دسته‌ای با همین نام وجود دارد.")


@transaction.atomic
def create_store_category(*, actor, store, name, parent=None, sort_order=0):
    name = _clean_name(name)
    _check_sort_order(sort_order)
    _check_parent(store, parent)
    _check_sibling_name(store, name, parent)
    try:
        with transaction.atomic():
            category = StoreCategory.objects.create(
                store=store, parent=parent, name=name, sort_order=sort_order
            )
    except IntegrityError:
        # دو درخواست هم‌زمان
        raise CatalogValidationError(
            "در این سطح، دسته‌ای با همین نام وجود دارد."
        ) from None
    log_event(
        action="catalog.store_category_created",
        actor=actor,
        store=store,
        target=category,
        metadata={
            "name": category.name,
            "parent_id": parent.pk if parent else None,
        },
    )
    return category


def _log_value(value):
    """مقدار قابل ذخیره در لاگ JSON: دسته به شناسه‌اش تبدیل می‌شود."""
    if isinstance(value, StoreCategory):
        return value.pk
    return value


@transaction.atomic
def update_store_category(*, actor, store, category, **changes):
    """تغییر نام، ترتیب، فعال بودن و پدر. حذف واقعی نداریم."""
    _check_same_store(store, category)
    _check_changes(changes, STORE_CATEGORY_EDITABLE, STORE_CATEGORY_IMMUTABLE)
    locked = StoreCategory.objects.select_for_update().get(pk=category.pk)
    if "name" in changes:
        changes["name"] = _clean_name(changes["name"])
    if "sort_order" in changes:
        _check_sort_order(changes["sort_order"])
    new_parent = changes["parent"] if "parent" in changes else locked.parent
    new_name = changes.get("name", locked.name)
    if "parent" in changes:
        _check_parent(store, new_parent, category=locked)
    if "parent" in changes or "name" in changes:
        _check_sibling_name(store, new_name, new_parent, exclude_pk=locked.pk)
    changed = _apply_changes(locked, changes)
    if changed:
        log_event(
            action="catalog.store_category_updated",
            actor=actor,
            store=store,
            target=locked,
            metadata={
                "changed": {
                    field: [_log_value(old), _log_value(new)]
                    for field, (old, new) in changed.items()
                }
            },
        )
    return locked


@transaction.atomic
def set_product_categories(*, actor, store, store_product, categories):
    """لیست دسته‌های کالا را با لیست جدید جایگزین می‌کند.

    اتصال تازه فقط به دستهٔ فعال ممکن است؛ اتصال‌های قدیمیِ دستهٔ
    غیرفعال‌شده اگر در لیست جدید بمانند، دست‌نخورده می‌مانند.
    """
    if store_product.store_id != store.pk:
        raise CatalogItemNotFoundError("کالای فروشگاه پیدا نشد.")
    wanted = {}
    for category in categories:
        _check_same_store(store, category)
        wanted.setdefault(category.pk, category)
    if len(wanted) > StoreCategory.MAX_PER_PRODUCT:
        raise CatalogValidationError(
            f"هر کالا حداکثر در {StoreCategory.MAX_PER_PRODUCT} دسته می‌تواند باشد."
        )
    offer = StoreProduct.objects.select_for_update().get(pk=store_product.pk)
    current = set(
        StoreProductCategory.objects.filter(store_product=offer).values_list(
            "store_category_id", flat=True
        )
    )
    to_add = [item for pk, item in wanted.items() if pk not in current]
    if StoreCategory.objects.filter(
        pk__in=[item.pk for item in to_add], is_active=False
    ).exists():
        raise CatalogValidationError("به دستهٔ غیرفعال نمی‌توان کالا اضافه کرد.")
    to_remove = current - set(wanted)
    if to_remove:
        StoreProductCategory.objects.filter(
            store_product=offer, store_category_id__in=to_remove
        ).delete()
    StoreProductCategory.objects.bulk_create(
        [StoreProductCategory(store_product=offer, store_category=item) for item in to_add]
    )
    if to_add or to_remove:
        log_event(
            action="catalog.store_product_categories_changed",
            actor=actor,
            store=store,
            target=offer,
            metadata={
                "added": sorted(item.pk for item in to_add),
                "removed": sorted(to_remove),
            },
        )
    return offer