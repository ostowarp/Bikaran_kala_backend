from django.db import transaction

from apps.catalog.categories.attribute_selectors import effective_links
from apps.catalog.common.service_helpers import (
    _apply_changes,
    _check_changes,
    _optional_text,
    _require_text,
)
from apps.catalog.common.text import normalize_persian_text
from apps.catalog.exceptions import CatalogValidationError, ProductNotEditableError
from apps.catalog.models import (
    CatalogProduct,
    CategoryAttribute,
    ProductVariant,
    StoreProduct,
    VariantOptionValue,
)
from apps.core.audit import log_event

NAME_MAX = 255
DESCRIPTION_MAX = 5000

PRODUCT_IMMUTABLE = {"status", "created_by", "created_by_store"}
ADMIN_EDITABLE = {
    "name",
    "english_name",
    "brand",
    "category",
    "unit",
    "description",
    "is_active",
}
# فروشنده نمی‌تواند کالای سراسری را غیرفعال کند
STORE_EDITABLE = ADMIN_EDITABLE - {"is_active"}


def _clean_text_fields(values):
    cleaned = dict(values)
    if "name" in cleaned:
        cleaned["name"] = _require_text(
            normalize_persian_text(cleaned["name"]), "نام کالا", NAME_MAX
        )
    if "english_name" in cleaned:
        cleaned["english_name"] = _optional_text(
            normalize_persian_text(cleaned["english_name"]),
            "نام انگلیسی کالا",
            NAME_MAX,
        )
    if "description" in cleaned:
        cleaned["description"] = _optional_text(
            cleaned["description"], "توضیح کالا", DESCRIPTION_MAX
        )
    if "is_active" in cleaned and not isinstance(cleaned["is_active"], bool):
        raise CatalogValidationError("فعال بودن باید بله یا خیر باشد.")
    return cleaned


def _check_brand(brand):
    if brand is not None and not brand.is_active:
        raise CatalogValidationError("برند انتخاب‌شده غیرفعال است.")


def _check_unit(unit):
    if unit is not None and not unit.is_active:
        raise CatalogValidationError("واحد انتخاب‌شده غیرفعال است.")


def _check_category(category):
    if category is None:
        return
    if not category.is_active:
        raise CatalogValidationError("دستهٔ انتخاب‌شده غیرفعال است.")
    if category.children.exists():
        raise CatalogValidationError(
            "کالا باید در آخرین سطح دسته‌بندی (دستهٔ بدون زیردسته) قرار بگیرد."
        )


def _default_unit(category):
    """واحد پیش‌فرض دسته، اگر وجود داشته باشد و فعال باشد."""
    unit = category.default_unit if category is not None else None
    if unit is not None and unit.is_active:
        return unit
    return None


def _check_category_compatible(product, category):
    """تغییر دسته وقتی مجاز است که مقدارهای ثبت‌شدهٔ کالا در دستهٔ جدید هم معتبر باشند."""
    spec_ids = set(product.spec_values.values_list("attribute_id", flat=True))
    variant_ids = set(
        VariantOptionValue.objects.filter(variant__product=product).values_list(
            "attribute_id", flat=True
        )
    )
    if not spec_ids and not variant_ids:
        return
    if category is None:
        raise CatalogValidationError(
            "این کالا مشخصات یا تنوع ثبت‌شده دارد و دسته‌اش را نمی‌توان خالی کرد."
        )
    links = effective_links(category)
    allowed_spec = {
        link.attribute_id for link in links if link.role == CategoryAttribute.Role.SPEC
    }
    allowed_variant = {
        link.attribute_id
        for link in links
        if link.role == CategoryAttribute.Role.VARIANT
    }
    if not spec_ids <= allowed_spec or not variant_ids <= allowed_variant:
        raise CatalogValidationError(
            "مشخصات یا تنوع ثبت‌شدهٔ کالا با دستهٔ جدید سازگار نیست."
        )


def _check_store_can_edit(store, product):
    if product.created_by_store_id != store.pk:
        raise ProductNotEditableError("این کالا متعلق به فروشگاه شما نیست.")
    editable_statuses = (CatalogProduct.Status.DRAFT, CatalogProduct.Status.REJECTED)
    if product.status not in editable_statuses:
        raise ProductNotEditableError(
            "کالای در انتظار تأیید یا تأییدشده قابل ویرایش نیست."
        )


@transaction.atomic
def create_product(
    *,
    actor,
    store,
    name,
    english_name="",
    brand=None,
    category=None,
    unit=None,
    description="",
):
    """کالای جدید همیشه پیش‌نویس است. store خالی یعنی ادمین ساخته است."""
    values = _clean_text_fields(
        {"name": name, "english_name": english_name, "description": description}
    )
    _check_brand(brand)
    _check_category(category)
    _check_unit(unit)
    if unit is None:
        unit = _default_unit(category)
    product = CatalogProduct.objects.create(
        name=values["name"],
        english_name=values["english_name"],
        description=values["description"],
        brand=brand,
        category=category,
        unit=unit,
        status=CatalogProduct.Status.DRAFT,
        created_by=actor,
        created_by_store=store,
    )
    ProductVariant.objects.create(product=product, is_default=True)
    log_event(
        action="catalog.product_created",
        actor=actor,
        store=store,
        target=product,
        metadata={"name": product.name, "status": product.status},
    )
    return product


@transaction.atomic
def update_product(*, actor, store, product, **changes):
    """ویرایش کالا. فروشنده فقط پیش‌نویس یا ردشدهٔ خودش را ویرایش می‌کند."""
    product = CatalogProduct.objects.select_for_update().get(pk=product.pk)
    if store is None:
        editable = ADMIN_EDITABLE
    else:
        _check_store_can_edit(store, product)
        editable = STORE_EDITABLE
    _check_changes(changes, editable, PRODUCT_IMMUTABLE)
    changes = _clean_text_fields(changes)

    brand = changes.get("brand")
    if brand is not None and brand.pk != product.brand_id:
        _check_brand(brand)
    unit = changes.get("unit")
    if unit is not None and unit.pk != product.unit_id:
        _check_unit(unit)

    if "category" in changes:
        category = changes["category"]
        new_id = category.pk if category is not None else None
        if new_id != product.category_id:
            if category is None and StoreProduct.objects.filter(
                variant__product_id=product.pk,
                online_enabled=True,
            ).exists():
                raise CatalogValidationError(
                    "تا وقتی فروش آنلاین روشن است، نمی‌توان دستهٔ کالا را خالی کرد."
                )
            _check_category(category)
            _check_category_compatible(product, category)
            current_unit = changes["unit"] if "unit" in changes else product.unit
            if current_unit is None:
                default = _default_unit(category)
                if default is not None:
                    changes["unit"] = default

    changed = _apply_changes(product, changes)
    if changed:
        log_event(
            action="catalog.product_updated",
            actor=actor,
            store=store,
            target=product,
            metadata={"changed": changed},
        )
    return product