from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.catalog.categories.attribute_selectors import effective_links
from apps.catalog.common.text import normalize_persian_text
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import (
    Attribute,
    AttributeOption,
    CatalogProduct,
    CategoryAttribute,
    ProductSpecValue,
)
from apps.catalog.products.variant_services import _lock_product, variant_problems
from apps.core.audit import log_event

SPEC_TEXT_MAX = 500
NUMBER_DECIMALS = 4
# ستون عددی ۱۸ رقم دارد که ۴ رقمش اعشار است
NUMBER_LIMIT = Decimal(10) ** 14


def _spec_links(product):
    """ویژگی‌های مشخصهٔ مجاز دستهٔ کالا: {شناسه ویژگی: ردیف}."""
    if product.category_id is None:
        raise CatalogValidationError(
            "برای ثبت مشخصات، ابتدا دستهٔ کالا را مشخص کنید."
        )
    return {
        link.attribute_id: link
        for link in effective_links(product.category)
        if link.role == CategoryAttribute.Role.SPEC
    }


def _row(option=None, value_number=None, value_boolean=None, value_text=None):
    return {
        "option": option,
        "value_number": value_number,
        "value_boolean": value_boolean,
        "value_text": value_text,
    }


def _row_key(row):
    option = row["option"]
    return (
        option.pk if option is not None else None,
        row["value_number"],
        row["value_boolean"],
        row["value_text"],
    )


def _stored_key(spec):
    return (spec.option_id, spec.value_number, spec.value_boolean, spec.value_text)


def _check_option(attribute, option):
    if not isinstance(option, AttributeOption):
        raise CatalogValidationError("مقدار این ویژگی باید یکی از گزینه‌هایش باشد.")
    if option.attribute_id != attribute.pk:
        raise CatalogValidationError("گزینه متعلق به این ویژگی نیست.")
    if not option.is_active:
        raise CatalogValidationError("گزینهٔ غیرفعال قابل استفاده نیست.")


def _clean_number(value):
    if isinstance(value, bool):
        raise CatalogValidationError("مقدار عددی معتبر نیست.")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise CatalogValidationError("مقدار عددی معتبر نیست.") from None
    if not number.is_finite():
        raise CatalogValidationError("مقدار عددی معتبر نیست.")
    if number.normalize().as_tuple().exponent < -NUMBER_DECIMALS:
        raise CatalogValidationError(
            f"مقدار عددی حداکثر {NUMBER_DECIMALS} رقم اعشار می‌تواند داشته باشد."
        )
    if abs(number) >= NUMBER_LIMIT:
        raise CatalogValidationError("مقدار عددی بیش از حد بزرگ است.")
    return number


def _clean_value(attribute, value):
    """مقدار را بررسی می‌کند و فهرست ردیف‌های ذخیره را برمی‌گرداند. خالی یعنی پاک‌کردن."""
    kinds = Attribute.ValueType
    kind = attribute.value_type
    if kind in (kinds.SELECT, kinds.COLOR):
        if value is None:
            return []
        _check_option(attribute, value)
        return [_row(option=value)]
    if kind == kinds.MULTI_SELECT:
        if value is None:
            return []
        if not isinstance(value, (list, tuple, set)):
            raise CatalogValidationError("مقدار این ویژگی باید فهرستی از گزینه‌ها باشد.")
        options = list(value)
        for option in options:
            _check_option(attribute, option)
        if len({option.pk for option in options}) != len(options):
            raise CatalogValidationError("گزینهٔ تکراری مجاز نیست.")
        return [_row(option=option) for option in options]
    if kind == kinds.NUMBER:
        if value is None:
            return []
        return [_row(value_number=_clean_number(value))]
    if kind == kinds.BOOLEAN:
        if value is None:
            return []
        if not isinstance(value, bool):
            raise CatalogValidationError("مقدار این ویژگی باید بله یا خیر باشد.")
        return [_row(value_boolean=value)]
    if value is not None and not isinstance(value, str):
        raise CatalogValidationError("مقدار این ویژگی باید متن باشد.")
    text = normalize_persian_text(value)
    if not text:
        return []
    if len(text) > SPEC_TEXT_MAX:
        raise CatalogValidationError("متن مشخصه بیش از حد طولانی است.")
    return [_row(value_text=text)]


@transaction.atomic
def set_product_specs(*, actor, store, product, specs):
    """مشخصات کالا را ثبت می‌کند. فقط ویژگی‌های داده‌شده عوض می‌شوند."""
    product = _lock_product(store, product.pk)
    if not specs:
        return product
    links = _spec_links(product)
    cleaned = {}
    for attribute, value in specs.items():
        if attribute.pk not in links:
            raise CatalogValidationError("این ویژگی، مشخصهٔ دستهٔ کالا نیست.")
        cleaned[attribute] = _clean_value(attribute, value)

    stored = {}
    for spec in product.spec_values.all():
        stored.setdefault(spec.attribute_id, []).append(spec)
    changed = []
    for attribute, rows in cleaned.items():
        old = {_stored_key(spec) for spec in stored.get(attribute.pk, [])}
        new = {_row_key(row) for row in rows}
        if old == new:
            continue
        ProductSpecValue.objects.filter(product=product, attribute=attribute).delete()
        ProductSpecValue.objects.bulk_create(
            [
                ProductSpecValue(product=product, attribute=attribute, **row)
                for row in rows
            ]
        )
        changed.append(attribute.code)
    if changed:
        log_event(
            action="catalog.product_specs_changed",
            actor=actor,
            store=store,
            target=product,
            metadata={"product_id": product.pk, "attributes": changed},
        )
    return product


def missing_required_specs(product):
    """ویژگی‌های اجباری دستهٔ کالا که هنوز مقدار ندارند (فهرست Attribute)."""
    if product.category_id is None:
        return []
    filled = set(product.spec_values.values_list("attribute_id", flat=True))
    missing = {}
    for link in effective_links(product.category):
        if (
            link.role == CategoryAttribute.Role.SPEC
            and link.is_required
            and link.attribute_id not in filled
        ):
            missing.setdefault(link.attribute_id, link.attribute)
    return list(missing.values())


@transaction.atomic
def approve_product(*, actor, product):
    """تأیید کالا توسط ادمین. برند لازم نیست. کمبودها یک‌جا گزارش می‌شوند."""
    product = _lock_product(None, product.pk)
    if product.status == CatalogProduct.Status.APPROVED:
        return product
    problems = []
    if product.category_id is None:
        problems.append("دستهٔ کالا مشخص نشده است.")
    if product.unit_id is None:
        problems.append("واحد شمارش کالا مشخص نشده است.")
    for attribute in missing_required_specs(product):
        problems.append(f"مشخصهٔ اجباری «{attribute.name}» مقدار ندارد.")
    problems.extend(variant_problems(product))
    if problems:
        raise CatalogValidationError(" ".join(problems))
    previous = product.status
    product.status = CatalogProduct.Status.APPROVED
    product.save(update_fields=["status", "updated_at"])
    log_event(
        action="catalog.product_approved",
        actor=actor,
        store=None,
        target=product,
        metadata={"product_id": product.pk, "previous_status": previous},
    )
    return product