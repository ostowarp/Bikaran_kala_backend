from django.db.models import Q
from django.utils import timezone

from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.discounts.models import Discount

TARGET_PRODUCT = "product"
TARGET_CATEGORY = "category"
TARGETS = (TARGET_PRODUCT, TARGET_CATEGORY)

LIST_RELATED = ("store_category", "store_product__variant__product")


def current_filter(now=None):
    """شرط «تخفیف الان در حال اعمال است»: فعال، شروع‌شده و تمام‌نشده."""
    now = now or timezone.now()
    return (
        Q(is_active=True)
        & (Q(starts_at__isnull=True) | Q(starts_at__lte=now))
        & (Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    )


def not_current_filter(now=None):
    """مخالف current_filter: غیرفعال، هنوز شروع‌نشده یا تمام‌شده."""
    now = now or timezone.now()
    return Q(is_active=False) | Q(starts_at__gt=now) | Q(ends_at__lte=now)


def is_current(discount, now=None):
    """همان شرط current_filter برای یک شیء در حافظه."""
    now = now or timezone.now()
    if not discount.is_active:
        return False
    if discount.starts_at is not None and discount.starts_at > now:
        return False
    if discount.ends_at is not None and discount.ends_at <= now:
        return False
    return True


def list_store_discounts(store, *, target=None, active=None):
    """تخفیف‌های یک فروشگاه، جدیدترین اول.

    target: None | "product" | "category".
    active: None (همه) | True (الان در حال اعمال) | False (بقیه).
    """
    if target is not None and target not in TARGETS:
        raise CatalogValidationError("مقدار «target» باید product یا category باشد.")
    queryset = Discount.objects.filter(store=store).select_related(*LIST_RELATED)
    if target == TARGET_PRODUCT:
        queryset = queryset.filter(store_product__isnull=False)
    elif target == TARGET_CATEGORY:
        queryset = queryset.filter(store_category__isnull=False)
    now = timezone.now()
    if active is True:
        queryset = queryset.filter(current_filter(now))
    elif active is False:
        queryset = queryset.filter(not_current_filter(now))
    return queryset


def get_store_discount(store, discount_id):
    """یک تخفیف همین فروشگاه؛ نبودن یا مال فروشگاه دیگر ⇒ ۴۰۴."""
    discount = (
        Discount.objects.filter(store=store, pk=discount_id)
        .select_related(*LIST_RELATED)
        .first()
    )
    if discount is None:
        raise CatalogItemNotFoundError("تخفیف پیدا نشد.")
    return discount