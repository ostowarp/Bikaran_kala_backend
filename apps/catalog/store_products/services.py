from django.db import IntegrityError, transaction

from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import CatalogProduct, PriceKind, StoreProduct
from apps.core.audit import log_event
from apps.pricing.models import TaxClass
from apps.stores.models import StoreStatus

SKU_MAX = 64
WARRANTY_DAYS_MAX = 3650
WARRANTY_PROVIDER_MAX = 100
STORE_PRODUCT_EDITABLE = {
    "sku",
    "is_active",
    "online_enabled",
    "tax_class",
    "warranty_days",
    "warranty_provider",
}
STORE_PRODUCT_IMMUTABLE = {"store", "variant", "created_by"}


def _clean_sku(sku):
    sku = (sku or "").strip()
    if len(sku) > SKU_MAX:
        raise CatalogValidationError(f"کد داخلی حداکثر {SKU_MAX} نویسه می‌تواند باشد.")
    return sku


def _check_sku_free(store, sku, exclude=None):
    if not sku:
        return
    others = StoreProduct.objects.filter(store=store, sku=sku)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    if others.exists():
        raise CatalogValidationError(
            "این کد داخلی برای کالای دیگری در فروشگاه شما استفاده شده است."
        )


def _check_sellable(variant):
    if not variant.is_active:
        raise CatalogValidationError("واریانت غیرفعال را نمی‌توان به فروشگاه اضافه کرد.")
    if not variant.product.is_active:
        raise CatalogValidationError("این کالا از سوی مدیریت غیرفعال شده است.")


def _check_can_enable_online(offer, *, is_active):
    if is_active is not True:
        raise CatalogValidationError("کالای غیرفعال فروشگاه را نمی‌توان آنلاین کرد.")
    product = CatalogProduct.objects.select_for_update().get(
        pk=offer.variant.product_id
    )
    if product.status != CatalogProduct.Status.APPROVED or not product.is_active:
        raise CatalogValidationError(
            "برای عرضه در بازارگاه، کالای کاتالوگ باید فعال و تاییدشده باشد."
        )
    if product.category_id is None:
        raise CatalogValidationError(
            "برای عرضه در بازارگاه، کالا باید دسته داشته باشد."
        )
    if offer.store.status != StoreStatus.ACTIVE:
        raise CatalogValidationError("فقط فروشگاه فعال می‌تواند کالا را آنلاین کند.")
    if not offer.prices.filter(kind=PriceKind.SALE).exists():
        raise CatalogValidationError("برای عرضه در بازارگاه، قیمت فروش لازم است.")


def _clean_warranty_days(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value <= WARRANTY_DAYS_MAX
    ):
        raise CatalogValidationError(
            f"مدت گارانتی باید عدد صحیحی بین 0 تا {WARRANTY_DAYS_MAX} روز باشد."
        )
    return value


def _clean_warranty_provider(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise CatalogValidationError("ارائه‌دهندهٔ گارانتی باید متن باشد.")
    value = value.strip()
    if len(value) > WARRANTY_PROVIDER_MAX:
        raise CatalogValidationError(
            f"ارائه‌دهندهٔ گارانتی حداکثر {WARRANTY_PROVIDER_MAX} نویسه می‌تواند باشد."
        )
    return value


def _check_warranty_pair(days, provider):
    if days == 0 and provider:
        raise CatalogValidationError(
            "برای کالای بدون گارانتی نمی‌توان ارائه‌دهندهٔ گارانتی ثبت کرد."
        )


def _check_tax_class(store, tax_class, current_id=None):
    """کلاس باید مال همین فروشگاه باشد. کلاس غیرفعال فقط اگر از قبل وصل بوده بماند."""
    if tax_class is None:
        return None
    if not isinstance(tax_class, TaxClass):
        raise CatalogValidationError("کلاس مالیاتی نامعتبر است.")
    if tax_class.store_id != store.pk:
        raise CatalogItemNotFoundError("کلاس مالیاتی پیدا نشد.")
    locked = TaxClass.objects.select_for_update().get(pk=tax_class.pk)
    if not locked.is_active and locked.pk != current_id:
        raise CatalogValidationError(
            "کلاس مالیاتی غیرفعال را نمی‌توان به کالا وصل کرد."
        )
    return locked


def _log_value(value):
    """مقدار قابل ذخیره در لاگ JSON: کلاس مالیاتی به شناسه‌اش تبدیل می‌شود."""
    if isinstance(value, TaxClass):
        return value.pk
    return value

@transaction.atomic
def add_store_product(
    *,
    actor,
    store,
    variant,
    sku="",
    tax_class=None,
    warranty_days=0,
    warranty_provider="",
):
    """واریانت کاتالوگ را به فروشگاه اضافه می‌کند. هیچ ردیف کاتالوگ تازه‌ای نمی‌سازد.

    دیدن‌داشتن کالا (یا اثبات با بارکد) کار لایهٔ selector است، نه این‌جا.
    """
    sku = _clean_sku(sku)
    warranty_days = _clean_warranty_days(warranty_days)
    warranty_provider = _clean_warranty_provider(warranty_provider)
    _check_warranty_pair(warranty_days, warranty_provider)
    _check_sellable(variant)
    if StoreProduct.objects.filter(store=store, variant=variant).exists():
        raise CatalogValidationError("این واریانت قبلاً به فروشگاه شما اضافه شده است.")
    _check_sku_free(store, sku)
    tax_class = _check_tax_class(store, tax_class)
    try:
        with transaction.atomic():
            offer = StoreProduct.objects.create(
                store=store,
                variant=variant,
                sku=sku,
                tax_class=tax_class,
                warranty_days=warranty_days,
                warranty_provider=warranty_provider,
                created_by=actor,
            )
    except IntegrityError:
        # دو درخواست هم‌زمان
        raise CatalogValidationError(
            "این واریانت یا کد داخلی قبلاً در فروشگاه ثبت شده است."
        ) from None
    log_event(
        action="catalog.store_product_added",
        actor=actor,
        store=store,
        target=offer,
        metadata={
            "variant_id": variant.pk,
            "product_id": variant.product_id,
            "sku": sku,
            "tax_class_id": tax_class.pk if tax_class else None,
            "warranty_days": warranty_days,
            "warranty_provider": warranty_provider,
        },
    )
    return offer


@transaction.atomic
def update_store_product(*, actor, store, store_product, **changes):
    """ویرایش کد داخلی و فعال بودن. حذف واقعی نداریم، فقط غیرفعال می‌شود."""
    if store_product.store_id != store.pk:
        raise CatalogItemNotFoundError("کالای فروشگاه پیدا نشد.")
    _check_changes(changes, STORE_PRODUCT_EDITABLE, STORE_PRODUCT_IMMUTABLE)
    offer = StoreProduct.objects.select_for_update().get(pk=store_product.pk)
    if "sku" in changes:
        changes["sku"] = _clean_sku(changes["sku"])
        if changes["sku"] != offer.sku:
            _check_sku_free(store, changes["sku"], exclude=offer)
    if changes.get("is_active") is True and not offer.is_active:
        _check_sellable(offer.variant)
    if "tax_class" in changes:
        changes["tax_class"] = _check_tax_class(
            store, changes["tax_class"], offer.tax_class_id
        )
    if "warranty_days" in changes:
        changes["warranty_days"] = _clean_warranty_days(changes["warranty_days"])
    if "warranty_provider" in changes:
        changes["warranty_provider"] = _clean_warranty_provider(
            changes["warranty_provider"]
        )
    if "warranty_days" in changes or "warranty_provider" in changes:
        _check_warranty_pair(
            changes.get("warranty_days", offer.warranty_days),
            changes.get("warranty_provider", offer.warranty_provider),
        )
    if "online_enabled" in changes:
        online_enabled = changes["online_enabled"]
        if not isinstance(online_enabled, bool):
            raise CatalogValidationError(
                "مقدار عرضه در بازارگاه باید روشن یا خاموش باشد."
            )
        if online_enabled and not offer.online_enabled:
            _check_can_enable_online(
                offer, is_active=changes.get("is_active", offer.is_active)
            )
    changed = _apply_changes(offer, changes)
    if changed:
        log_event(
            action="catalog.store_product_updated",
            actor=actor,
            store=store,
            target=offer,
            metadata={
                "variant_id": offer.variant_id,
                "changed": {
                    field: [_log_value(old), _log_value(new)]
                    for field, (old, new) in changed.items()
                },
            },
        )
    return offer