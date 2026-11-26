from django.db import IntegrityError, transaction

from apps.catalog.common.service_helpers import _apply_changes, _check_changes
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import StoreProduct
from apps.core.audit import log_event

SKU_MAX = 64
STORE_PRODUCT_EDITABLE = {"sku", "is_active"}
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


@transaction.atomic
def add_store_product(*, actor, store, variant, sku=""):
    """واریانت کاتالوگ را به فروشگاه اضافه می‌کند. هیچ ردیف کاتالوگ تازه‌ای نمی‌سازد.

    دیدن‌داشتن کالا (یا اثبات با بارکد) کار لایهٔ selector است، نه این‌جا.
    """
    sku = _clean_sku(sku)
    _check_sellable(variant)
    if StoreProduct.objects.filter(store=store, variant=variant).exists():
        raise CatalogValidationError("این واریانت قبلاً به فروشگاه شما اضافه شده است.")
    _check_sku_free(store, sku)
    try:
        with transaction.atomic():
            offer = StoreProduct.objects.create(
                store=store, variant=variant, sku=sku, created_by=actor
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
    changed = _apply_changes(offer, changes)
    if changed:
        log_event(
            action="catalog.store_product_updated",
            actor=actor,
            store=store,
            target=offer,
            metadata={"variant_id": offer.variant_id, "changed": changed},
        )
    return offer