from django.db import transaction

from apps.catalog.common.service_helpers import (
    _apply_changes,
    _check_changes,
    _optional_text,
    _require_text,
    _validate_slug,
)
from apps.catalog.exceptions import CatalogValidationError, CodeAlreadyExistsError
from apps.catalog.models import Attribute, Category, CategoryAttribute
from apps.core.audit import log_event



CATEGORY_EDITABLE = {
    "parent", "name", "slug", "icon", "description", "sort_order",
    "seo_title", "seo_description", "seo_keywords", "noindex",
    "is_active", "show_in_menu", "is_featured", "default_unit",
}
CATEGORY_IMMUTABLE = set()
CATEGORY_TEXT_LIMITS = {
    "icon": ("آیکون", 50),
    "seo_title": ("عنوان سئو", 120),
    "seo_description": ("توضیح سئو", 300),
    "seo_keywords": ("کلیدواژه‌های سئو", 255),
}


# ---------- دسته‌بندی سراسری ----------



def _clean_category_values(values):
    cleaned = dict(values)
    if "name" in cleaned:
        cleaned["name"] = _require_text(cleaned["name"], "نام دسته", 100)
    if "slug" in cleaned:
        cleaned["slug"] = _validate_slug(cleaned["slug"])
    for field, (label, limit) in CATEGORY_TEXT_LIMITS.items():
        if field in cleaned:
            cleaned[field] = _optional_text(cleaned[field], label, limit)
    if "description" in cleaned:
        cleaned["description"] = (cleaned["description"] or "").strip()
    return cleaned


def _category_depth(category):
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
            Category.objects.filter(parent_id__in=level).values_list("pk", flat=True)
        )
        if not level:
            return height
        height += 1
        if height > Category.MAX_DEPTH + 1:
            return height


def _check_parent(parent, *, category=None):
    if parent is None:
        return
    if category is not None:
        node = parent
        while node is not None:
            if node.pk == category.pk:
                raise CatalogValidationError(
                    "دسته نمی‌تواند زیرمجموعهٔ خودش یا زیرشاخه‌هایش باشد."
                )
            node = node.parent
    own_height = _subtree_height(category) if category is not None else 1
    if _category_depth(parent) + own_height > Category.MAX_DEPTH:
        raise CatalogValidationError(
            f"دسته‌بندی حداکثر {Category.MAX_DEPTH} سطح می‌تواند داشته باشد."
        )


def _check_sibling_name(name, parent, *, exclude_pk=None):
    clash = Category.objects.filter(parent=parent, name=name)
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise CatalogValidationError("در این والد، دسته‌ای با همین نام وجود دارد.")


def _check_slug_free(slug, *, exclude_pk=None):
    clash = Category.objects.filter(slug=slug)
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise CodeAlreadyExistsError("این نامک قبلاً استفاده شده است.")


def _check_default_unit(unit):
    if unit is not None and not unit.is_active:
        raise CatalogValidationError("واحد انتخاب‌شده غیرفعال است.")


@transaction.atomic
def create_category(
    *,
    actor,
    name,
    slug,
    parent=None,
    icon="",
    description="",
    sort_order=0,
    seo_title="",
    seo_description="",
    seo_keywords="",
    noindex=False,
    is_active=True,
    show_in_menu=False,
    is_featured=False,
    default_unit=None,
):
    values = _clean_category_values(
        {
            "name": name,
            "slug": slug,
            "icon": icon,
            "description": description,
            "seo_title": seo_title,
            "seo_description": seo_description,
            "seo_keywords": seo_keywords,
        }
    )
    _check_parent(parent)
    _check_sibling_name(values["name"], parent)
    _check_slug_free(values["slug"])
    _check_default_unit(default_unit)
    category = Category.objects.create(
        parent=parent,
        sort_order=sort_order,
        noindex=noindex,
        is_active=is_active,
        show_in_menu=show_in_menu,
        is_featured=is_featured,
        default_unit=default_unit,
        **values,
    )
    log_event(
        action="catalog.category_created",
        actor=actor,
        target=category,
        metadata={
            "slug": category.slug,
            "name": category.name,
            "parent": parent.slug if parent else None,
        },
    )
    return category


@transaction.atomic
def update_category(*, actor, category, **changes):
    _check_changes(changes, CATEGORY_EDITABLE, CATEGORY_IMMUTABLE)
    changes = _clean_category_values(changes)

    new_parent = changes["parent"] if "parent" in changes else category.parent
    new_name = changes.get("name", category.name)
    
    if "parent" in changes:
        _check_parent(new_parent, category=category)
        _check_attribute_conflicts_on_move(category, new_parent)
        
    if "parent" in changes or "name" in changes:
        _check_sibling_name(new_name, new_parent, exclude_pk=category.pk)
    if "slug" in changes:
        _check_slug_free(changes["slug"], exclude_pk=category.pk)
    if "default_unit" in changes:
        _check_default_unit(changes["default_unit"])

    changed = _apply_changes(category, changes)
    if changed:
        log_event(
            action="catalog.category_updated",
            actor=actor,
            target=category,
            metadata={"slug": category.slug, "changed": changed},
        )
    return category

def _ancestor_ids(category):
    """شناسهٔ همهٔ والدهای دسته (بدون خودش)."""
    ids = []
    node = category.parent
    while node is not None:
        ids.append(node.pk)
        node = node.parent
    return ids


def _descendant_ids(category):
    """شناسهٔ همهٔ نوادگان دسته (بدون خودش)."""
    result = []
    level = [category.pk]
    while level:
        level = list(
            Category.objects.filter(parent_id__in=level).values_list("pk", flat=True)
        )
        result.extend(level)
    return result


def _check_attribute_conflicts_on_move(category, new_parent):
    """با جابه‌جایی، ویژگی تکراری بین والدهای جدید و شاخهٔ این دسته نباید پیش بیاید."""
    if new_parent is None:
        return
    above = [new_parent.pk, *_ancestor_ids(new_parent)]
    below = [category.pk, *_descendant_ids(category)]
    above_attrs = set(
        CategoryAttribute.objects.filter(category_id__in=above).values_list(
            "attribute_id", flat=True
        )
    )
    below_attrs = set(
        CategoryAttribute.objects.filter(category_id__in=below).values_list(
            "attribute_id", flat=True
        )
    )
    clash = above_attrs & below_attrs
    if clash:
        codes = sorted(
            Attribute.objects.filter(pk__in=clash).values_list("code", flat=True)
        )
        raise CatalogValidationError(
            "با این جابه‌جایی ویژگی تکراری در شاخه ایجاد می‌شود: " + "، ".join(codes)
        )



