from django.utils import timezone

from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)
from apps.catalog.models import CatalogProduct, Category
from apps.discounts.models import PlatformDiscount
from apps.discounts.store_discounts.selectors import (
    current_filter,
    not_current_filter,
)

LIST_RELATED = ("catalog_product", "category")


def list_platform_discounts(*, target=None, active=None):
    """تخفیف‌های پلتفرم، جدیدترین اول.

    target: None | "all" | "product" | "category".
    active: None (همه) | True (الان در حال اعمال) | False (بقیه).
    """
    if target is not None and target not in PlatformDiscount.Target.values:
        raise CatalogValidationError(
            "مقدار «target» باید all، product یا category باشد."
        )
    queryset = PlatformDiscount.objects.select_related(*LIST_RELATED)
    if target is not None:
        queryset = queryset.filter(target_type=target)
    now = timezone.now()
    if active is True:
        queryset = queryset.filter(current_filter(now))
    elif active is False:
        queryset = queryset.filter(not_current_filter(now))
    return queryset


def get_platform_discount(discount_id):
    """یک تخفیف پلتفرم؛ نبودن ⇒ ۴۰۴."""
    discount = (
        PlatformDiscount.objects.filter(pk=discount_id)
        .select_related(*LIST_RELATED)
        .first()
    )
    if discount is None:
        raise CatalogItemNotFoundError("تخفیف پیدا نشد.")
    return discount


def find_catalog_product(product_id):
    """کالای کاتالوگ از بدنهٔ درخواست؛ نبودن ⇒ ۴۰۰."""
    product = CatalogProduct.objects.filter(pk=product_id).first()
    if product is None:
        raise CatalogValidationError("کالای کاتالوگ پیدا نشد.")
    return product


def find_category(category_id):
    """دستهٔ سراسری از بدنهٔ درخواست؛ نبودن ⇒ ۴۰۰."""
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        raise CatalogValidationError("دستهٔ سراسری پیدا نشد.")
    return category