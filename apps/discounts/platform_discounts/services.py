from django.db import transaction

from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from apps.catalog.exceptions import CatalogValidationError
from apps.core.audit import log_event
from apps.discounts.models import PlatformDiscount
from apps.discounts.store_discounts.services import (
    _check_active_flag,
    _check_moment,
    _check_not_past,
    _check_percent,
    _check_period,
    _iso,
    _log_value,
)

DISCOUNT_EDITABLE = {"percent", "starts_at", "ends_at", "is_active"}
DISCOUNT_IMMUTABLE = {"target_type", "catalog_product", "category"}


def _check_target(target_type, catalog_product, category):
    kinds = PlatformDiscount.Target
    if target_type not in kinds.values:
        raise CatalogValidationError("نوع هدف تخفیف معتبر نیست.")
    if target_type == kinds.ALL:
        valid = catalog_product is None and category is None
        message = "برای «همهٔ کالاها» کالا یا دسته نباید مشخص شود."
    elif target_type == kinds.PRODUCT:
        valid = catalog_product is not None and category is None
        message = "برای «یک کالا» فقط کالای کاتالوگ باید مشخص شود."
    else:
        valid = category is not None and catalog_product is None
        message = "برای «یک دسته» فقط دستهٔ سراسری باید مشخص شود."
    if not valid:
        raise CatalogValidationError(message)


@transaction.atomic
def create_platform_discount(
    *,
    actor,
    target_type,
    percent,
    catalog_product=None,
    category=None,
    starts_at=None,
    ends_at=None,
):
    """ساخت تخفیف درصدی پلتفرم (فقط بازارگاه)."""
    _check_target(target_type, catalog_product, category)
    _check_percent(percent)
    _check_moment(starts_at, "زمان شروع")
    _check_moment(ends_at, "زمان پایان")
    _check_period(starts_at, ends_at)
    _check_not_past(ends_at)
    discount = PlatformDiscount.objects.create(
        target_type=target_type,
        catalog_product=catalog_product,
        category=category,
        percent=percent,
        starts_at=starts_at,
        ends_at=ends_at,
        created_by=actor,
    )
    log_event(
        action="discounts.platform_discount_created",
        actor=actor,
        target=discount,
        metadata={
            "percent": percent,
            "target_type": target_type,
            "catalog_product_id": getattr(catalog_product, "pk", None),
            "category_id": category.pk if category else None,
            "starts_at": _iso(starts_at),
            "ends_at": _iso(ends_at),
        },
    )
    return discount


@transaction.atomic
def update_platform_discount(*, actor, discount, **changes):
    """تغییر درصد، زمان و فعال بودن. هدف تغییر نمی‌کند."""
    _check_changes(changes, DISCOUNT_EDITABLE, DISCOUNT_IMMUTABLE)
    locked = PlatformDiscount.objects.select_for_update().get(pk=discount.pk)
    if "percent" in changes:
        _check_percent(changes["percent"])
    if "is_active" in changes:
        _check_active_flag(changes["is_active"])
    if "starts_at" in changes:
        _check_moment(changes["starts_at"], "زمان شروع")
    if "ends_at" in changes:
        _check_moment(changes["ends_at"], "زمان پایان")
    starts_at = changes.get("starts_at", locked.starts_at)
    ends_at = changes.get("ends_at", locked.ends_at)
    _check_period(starts_at, ends_at)
    if "ends_at" in changes and changes["ends_at"] != locked.ends_at:
        _check_not_past(changes["ends_at"])
    changed = _apply_changes(locked, changes)
    if changed:
        log_event(
            action="discounts.platform_discount_updated",
            actor=actor,
            target=locked,
            metadata={
                "changed": {
                    field: [_log_value(old), _log_value(new)]
                    for field, (old, new) in changed.items()
                }
            },
        )
    return locked