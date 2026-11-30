from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.core.audit import log_event
from apps.discounts.models import MAX_PERCENT, MIN_PERCENT, Discount

DISCOUNT_EDITABLE = {"percent", "starts_at", "ends_at", "channel", "is_active"}
DISCOUNT_IMMUTABLE = {"store", "store_product", "store_category"}


def _check_target(store, store_product, store_category):
    if (store_product is None) == (store_category is None):
        raise CatalogValidationError(
            "دقیقاً یکی از «کالای فروشگاه» یا «دستهٔ فروشگاه» باید مشخص شود."
        )
    if store_product is not None and store_product.store_id != store.pk:
        raise CatalogValidationError("کالای فروشگاه پیدا نشد.")
    if store_category is not None and store_category.store_id != store.pk:
        raise CatalogValidationError("دستهٔ فروشگاه پیدا نشد.")


def _check_percent(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not MIN_PERCENT <= value <= MAX_PERCENT
    ):
        raise CatalogValidationError(
            f"درصد تخفیف باید عدد صحیح بین {MIN_PERCENT} و {MAX_PERCENT} باشد."
        )


def _check_channel(value):
    if value not in Discount.Channel.values:
        raise CatalogValidationError("کانال تخفیف معتبر نیست.")


def _check_moment(value, label):
    if value is None:
        return
    if not isinstance(value, datetime) or timezone.is_naive(value):
        raise CatalogValidationError(
            f"{label} باید تاریخ و ساعت معتبر (همراه با منطقهٔ زمانی) باشد."
        )


def _check_period(starts_at, ends_at):
    if starts_at is not None and ends_at is not None and ends_at <= starts_at:
        raise CatalogValidationError("پایان تخفیف باید بعد از شروع آن باشد.")


def _check_not_past(ends_at):
    if ends_at is not None and ends_at <= timezone.now():
        raise CatalogValidationError("پایان تخفیف نمی‌تواند در گذشته باشد.")


def _check_active_flag(value):
    if not isinstance(value, bool):
        raise CatalogValidationError("فعال بودن باید بله یا خیر باشد.")


def _iso(value):
    return value.isoformat() if value is not None else None


def _log_value(value):
    """مقدار قابل ذخیره در لاگ JSON: تاریخ به متن تبدیل می‌شود."""
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@transaction.atomic
def create_discount(
    *,
    actor,
    store,
    percent,
    store_product=None,
    store_category=None,
    starts_at=None,
    ends_at=None,
    channel=Discount.Channel.ALL,
):
    """ساخت تخفیف درصدی روی یک کالای فروشگاه یا یک دستهٔ شخصی."""
    _check_target(store, store_product, store_category)
    _check_percent(percent)
    _check_channel(channel)
    _check_moment(starts_at, "زمان شروع")
    _check_moment(ends_at, "زمان پایان")
    _check_period(starts_at, ends_at)
    _check_not_past(ends_at)
    discount = Discount.objects.create(
        store=store,
        store_product=store_product,
        store_category=store_category,
        percent=percent,
        starts_at=starts_at,
        ends_at=ends_at,
        channel=channel,
        created_by=actor,
    )
    log_event(
        action="discounts.discount_created",
        actor=actor,
        store=store,
        target=discount,
        metadata={
            "percent": percent,
            "channel": channel,
            "store_product_id": store_product.pk if store_product else None,
            "store_category_id": store_category.pk if store_category else None,
            "starts_at": _iso(starts_at),
            "ends_at": _iso(ends_at),
        },
    )
    return discount


@transaction.atomic
def update_discount(*, actor, store, discount, **changes):
    """تغییر درصد، زمان، کانال و فعال بودن. هدف و فروشگاه تغییر نمی‌کنند."""
    if discount.store_id != store.pk:
        raise CatalogItemNotFoundError("تخفیف پیدا نشد.")
    _check_changes(changes, DISCOUNT_EDITABLE, DISCOUNT_IMMUTABLE)
    locked = Discount.objects.select_for_update().get(pk=discount.pk)
    if "percent" in changes:
        _check_percent(changes["percent"])
    if "channel" in changes:
        _check_channel(changes["channel"])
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
            action="discounts.discount_updated",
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