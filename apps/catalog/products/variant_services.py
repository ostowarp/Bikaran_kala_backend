from django.db import transaction

from apps.catalog.categories.attribute_selectors import effective_links
from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from apps.catalog.common.text import normalize_persian_text
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import (
    CatalogProduct,
    CategoryAttribute,
    ProductVariant,
    VariantOptionValue,
)
from apps.catalog.products.services import _check_store_can_edit
from apps.core.audit import log_event

VARIANT_NAME_MAX = 255
# حدها باید با قیدهای مدل ProductVariant یکی باشند
DIMENSION_FIELDS = {
    "weight_grams": ("وزن", 1_000_000),
    "length_mm": ("طول", 100_000),
    "width_mm": ("عرض", 100_000),
    "height_mm": ("ارتفاع", 100_000),
}
VARIANT_EDITABLE = {"name", "is_active", *DIMENSION_FIELDS}
# is_default فقط با set_default_variant عوض می‌شود
VARIANT_IMMUTABLE = {"product", "is_default"}


def _lock_product(store, product_id):
    """کالا را قفل می‌کند و دسترسی فروشگاه را می‌سنجد. store خالی یعنی ادمین."""
    product = CatalogProduct.objects.select_for_update().get(pk=product_id)
    if store is not None:
        _check_store_can_edit(store, product)
    return product


def _lock_variant(store, variant):
    product = _lock_product(store, variant.product_id)
    return product, ProductVariant.objects.get(pk=variant.pk)


def _clean_variant_name(name):
    name = normalize_persian_text(name)
    if len(name) > VARIANT_NAME_MAX:
        raise CatalogValidationError("نام واریانت بیش از حد طولانی است.")
    return name

def _clean_dimension(field, value):
    """عدد صحیح در بازه یا None (یعنی نامشخص)."""
    if value is None:
        return None
    label, maximum = DIMENSION_FIELDS[field]
    if isinstance(value, bool) or not isinstance(value, int):
        raise CatalogValidationError(f"{label} باید عدد صحیح باشد.")
    if not 1 <= value <= maximum:
        raise CatalogValidationError(f"{label} باید بین 1 و {maximum} باشد.")
    return value

def _variant_links(product):
    """ویژگی‌های تنوع مجاز دستهٔ کالا: {شناسه ویژگی: ردیف}."""
    if product.category_id is None:
        raise CatalogValidationError(
            "برای ثبت مقدار تنوع، ابتدا دستهٔ کالا را مشخص کنید."
        )
    return {
        link.attribute_id: link
        for link in effective_links(product.category)
        if link.role == CategoryAttribute.Role.VARIANT
    }


def _clean_option_values(product, option_values):
    """خروجی: {شناسه ویژگی: (ویژگی، گزینه)} پس از بررسی."""
    if not option_values:
        return {}
    links = _variant_links(product)
    cleaned = {}
    for attribute, option in option_values.items():
        if attribute.pk not in links:
            raise CatalogValidationError(
                "این ویژگی، ویژگی تنوع دستهٔ کالا نیست."
            )
        if option.attribute_id != attribute.pk:
            raise CatalogValidationError("گزینه متعلق به این ویژگی نیست.")
        if not option.is_active:
            raise CatalogValidationError("گزینهٔ غیرفعال قابل استفاده نیست.")
        cleaned[attribute.pk] = (attribute, option)
    return cleaned


def _option_map(variant):
    return {v.attribute_id: v.option_id for v in variant.option_values.all()}


def _check_unique_combination(product, cleaned, exclude_variant=None):
    """دو واریانت یک کالا نباید دقیقاً یک ترکیب گزینه داشته باشند."""
    if not cleaned:
        return
    wanted = {attribute_id: option.pk for attribute_id, (_, option) in cleaned.items()}
    others = ProductVariant.objects.filter(product=product)
    if exclude_variant is not None:
        others = others.exclude(pk=exclude_variant.pk)
    for other in others.prefetch_related("option_values"):
        if _option_map(other) == wanted:
            raise CatalogValidationError(
                "واریانت دیگری با همین ترکیب ویژگی‌ها وجود دارد."
            )


def _replace_options(variant, cleaned):
    """مقدارهای تنوع را کامل جایگزین می‌کند. اگر تغییری نبود None برمی‌گرداند."""
    old = _option_map(variant)
    new = {attribute_id: option.pk for attribute_id, (_, option) in cleaned.items()}
    if old == new:
        return None
    variant.option_values.all().delete()
    VariantOptionValue.objects.bulk_create(
        [
            VariantOptionValue(variant=variant, attribute=attribute, option=option)
            for attribute, option in cleaned.values()
        ]
    )
    return {"old": old, "new": new}


@transaction.atomic
def create_variant(
    *,
    actor,
    store,
    product,
    name="",
    option_values=None,
    weight_grams=None,
    length_mm=None,
    width_mm=None,
    height_mm=None,
):
    """واریانت جدید (غیرپیش‌فرض). سقف تعداد، همهٔ واریانت‌ها را می‌شمارد."""
    product = _lock_product(store, product.pk)
    if product.variants.count() >= CatalogProduct.MAX_VARIANTS:
        raise CatalogValidationError(
            f"هر کالا حداکثر {CatalogProduct.MAX_VARIANTS} واریانت می‌تواند داشته باشد."
        )
    name = _clean_variant_name(name)
    cleaned = _clean_option_values(product, option_values)
    _check_unique_combination(product, cleaned)

    dimensions = {
        "weight_grams": weight_grams,
        "length_mm": length_mm,
        "width_mm": width_mm,
        "height_mm": height_mm,
    }
    dimensions = {
        field: _clean_dimension(field, value) for field, value in dimensions.items()
    }
    given = {field: value for field, value in dimensions.items() if value is not None}
    variant = ProductVariant.objects.create(product=product, name=name, **dimensions)
    change = _replace_options(variant, cleaned)
    log_event(
        action="catalog.variant_created",
        actor=actor,
        store=store,
        target=variant,
        metadata={
            "product_id": product.pk,
            "name": name,
            "options": change["new"] if change else {},
            **({"dimensions": given} if given else {}),
        },
    )
    return variant


@transaction.atomic
def update_variant(*, actor, store, variant, **changes):
    """ویرایش نام و فعال بودن. واریانت پیش‌فرض را نمی‌شود غیرفعال کرد."""
    product, variant = _lock_variant(store, variant)
    _check_changes(changes, VARIANT_EDITABLE, VARIANT_IMMUTABLE)
    if "name" in changes:
        changes["name"] = _clean_variant_name(changes["name"])
    for field in DIMENSION_FIELDS:
        if field in changes:
            changes[field] = _clean_dimension(field, changes[field])
    if "is_active" in changes and not changes["is_active"] and variant.is_default:
        raise CatalogValidationError(
            "واریانت پیش‌فرض را نمی‌توان غیرفعال کرد. ابتدا پیش‌فرض را عوض کنید."
        )
    changed = _apply_changes(variant, changes)
    if changed:
        log_event(
            action="catalog.variant_updated",
            actor=actor,
            store=store,
            target=variant,
            metadata={"product_id": product.pk, "changed": changed},
        )
    return variant


@transaction.atomic
def set_variant_options(*, actor, store, variant, option_values):
    """کل مقدارهای تنوع واریانت را جایگزین می‌کند. دیکشنری خالی یعنی پاک‌کردن."""
    product, variant = _lock_variant(store, variant)
    cleaned = _clean_option_values(product, option_values)
    _check_unique_combination(product, cleaned, exclude_variant=variant)
    change = _replace_options(variant, cleaned)
    if change:
        log_event(
            action="catalog.variant_options_changed",
            actor=actor,
            store=store,
            target=variant,
            metadata={"product_id": product.pk, **change},
        )
    return variant


@transaction.atomic
def set_default_variant(*, actor, store, variant):
    """واریانت پیش‌فرض را عوض می‌کند. فقط روی واریانت فعال ممکن است."""
    product, variant = _lock_variant(store, variant)
    if variant.is_default:
        return variant
    if not variant.is_active:
        raise CatalogValidationError("واریانت غیرفعال نمی‌تواند پیش‌فرض شود.")
    previous = ProductVariant.objects.filter(product=product, is_default=True).first()
    if previous is not None:
        previous.is_default = False
        previous.save(update_fields=["is_default", "updated_at"])
    variant.is_default = True
    variant.save(update_fields=["is_default", "updated_at"])
    log_event(
        action="catalog.variant_default_changed",
        actor=actor,
        store=store,
        target=variant,
        metadata={
            "product_id": product.pk,
            "previous_variant_id": previous.pk if previous else None,
        },
    )
    return variant


def _basic_variant_problems(product):
    """فهرست مشکل‌های ناقص‌بودن تنوع (متن فارسی). خالی یعنی مشکلی نیست."""
    active = list(product.variants.filter(is_active=True).prefetch_related("option_values"))
    if not active:
        return ["کالا باید حداقل یک واریانت فعال داشته باشد."]
    if len(active) == 1:
        return []
    problems = []
    for variant in active:
        if not variant.option_values.all():
            label = variant.name or f"شمارهٔ {variant.pk}"
            problems.append(f"واریانت {label} مقدار تنوع ندارد.")
    return problems


def variant_problems(product):
    """مشکل‌های پایه و کمبود ویژگی‌های تنوعِ اجباریِ دسته (متن فارسی)."""
    problems = _basic_variant_problems(product)
    active = list(
        product.variants.filter(is_active=True).prefetch_related("option_values")
    )
    if len(active) < 2 or product.category_id is None:
        return problems
    required = [
        link.attribute
        for link in effective_links(product.category)
        if link.role == CategoryAttribute.Role.VARIANT and link.is_required
    ]
    if not required:
        return problems
    for variant in active:
        have = {value.attribute_id for value in variant.option_values.all()}
        if not have:
            continue  # پیام «مقدار تنوع ندارد» قبلاً ثبت شده است
        label = variant.name or f"شمارهٔ {variant.pk}"
        for attribute in required:
            if attribute.pk not in have:
                problems.append(
                    f"واریانت {label} مقدار «{attribute.name}» را ندارد."
                )
    return problems