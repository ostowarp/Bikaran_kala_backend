from django.db import transaction

from apps.core.audit import log_event

from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import CategoryAttribute
from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from .services import _ancestor_ids, _descendant_ids


LINK_EDITABLE = {"role", "is_required", "is_filterable", "sort_order", "is_active"}
LINK_IMMUTABLE = {"category", "attribute"}


def _check_role_and_filter(attribute, role, is_filterable):
    if role not in CategoryAttribute.Role.values:
        raise CatalogValidationError("نقش ویژگی معتبر نیست.")
    if (
        role == CategoryAttribute.Role.VARIANT
        and attribute.value_type not in CategoryAttribute.VARIANT_VALUE_TYPES
    ):
        raise CatalogValidationError(
            "فقط ویژگی‌های انتخابی (تک‌گزینه) و رنگ می‌توانند ویژگی تنوع (واریانت) باشند."
        )
    if (
        is_filterable
        and attribute.value_type not in CategoryAttribute.FILTERABLE_VALUE_TYPES
    ):
        raise CatalogValidationError("ویژگی متنی قابل فیلتر نیست.")


def _check_branch_conflict(category, attribute):
    """ویژگی نباید در والدها یا زیرشاخه‌های این دسته تعریف شده باشد."""
    related = [*_ancestor_ids(category), *_descendant_ids(category)]
    clash = (
        CategoryAttribute.objects.filter(category_id__in=related, attribute=attribute)
        .select_related("category")
        .first()
    )
    if clash:
        raise CatalogValidationError(
            f"این ویژگی قبلاً برای دستهٔ «{clash.category.name}» در همین شاخه "
            "تعریف شده است و دوباره قابل تعریف نیست."
        )


@transaction.atomic
def add_category_attribute(
    *,
    actor,
    category,
    attribute,
    role=CategoryAttribute.Role.SPEC,
    is_required=False,
    is_filterable=False,
    sort_order=0,
):
    if not attribute.is_active:
        raise CatalogValidationError("ویژگی انتخاب‌شده غیرفعال است.")
    _check_role_and_filter(attribute, role, is_filterable)
    if CategoryAttribute.objects.filter(category=category, attribute=attribute).exists():
        raise CatalogValidationError(
            "این ویژگی قبلاً برای این دسته ثبت شده است (اگر غیرفعال است، آن را فعال کنید)."
        )
    _check_branch_conflict(category, attribute)
    link = CategoryAttribute.objects.create(
        category=category,
        attribute=attribute,
        role=role,
        is_required=is_required,
        is_filterable=is_filterable,
        sort_order=sort_order,
    )
    log_event(
        action="catalog.category_attribute_added",
        actor=actor,
        target=link,
        metadata={
            "category": category.slug,
            "attribute": attribute.code,
            "role": link.role,
        },
    )
    return link


@transaction.atomic
def update_category_attribute(*, actor, link, **changes):
    _check_changes(changes, LINK_EDITABLE, LINK_IMMUTABLE)
    attribute = link.attribute
    role = changes.get("role", link.role)
    is_filterable = changes.get("is_filterable", link.is_filterable)
    _check_role_and_filter(attribute, role, is_filterable)
    if changes.get("is_active") and not link.is_active and not attribute.is_active:
        raise CatalogValidationError("ویژگی غیرفعال است و ردیف آن فعال نمی‌شود.")
    changed = _apply_changes(link, changes)
    if changed:
        log_event(
            action="catalog.category_attribute_updated",
            actor=actor,
            target=link,
            metadata={
                "category": link.category.slug,
                "attribute": attribute.code,
                "changed": changed,
            },
        )
    return link