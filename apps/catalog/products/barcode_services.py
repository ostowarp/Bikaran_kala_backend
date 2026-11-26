from django.db import IntegrityError, transaction

from apps.catalog.exceptions import (
    BarcodeAlreadyUsedError,
    BarcodeBelongsToOtherProductError,
    CatalogItemNotFoundError,
    CatalogValidationError,
)
from apps.catalog.models import Barcode, CatalogProduct, VariantBarcode
from apps.catalog.products.selectors import visible_to_store_q
from apps.catalog.products.variant_services import _lock_product, _lock_variant
from apps.core.audit import log_event

# ارقام فارسی (۰-۹) و عربی (٠-٩) به ارقام لاتین
_DIGIT_TABLE = {
    **{0x06F0 + i: ord("0") + i for i in range(10)},
    **{0x0660 + i: ord("0") + i for i in range(10)},
}


def normalize_barcode(code):
    """ارقام را لاتین و فاصله‌ها را حذف می‌کند. فقط رقم، طول ۸ تا ۱۴."""
    text = "".join(str(code or "").translate(_DIGIT_TABLE).split())
    if not (text.isascii() and text.isdigit()):
        raise CatalogValidationError("بارکد باید فقط از رقم تشکیل شده باشد.")
    if not Barcode.MIN_LENGTH <= len(text) <= Barcode.MAX_LENGTH:
        raise CatalogValidationError(
            f"طول بارکد باید بین {Barcode.MIN_LENGTH} تا {Barcode.MAX_LENGTH} رقم باشد."
        )
    return text


def _check_code_free(store, product, code):
    """اگر بارکد قبلاً ثبت شده، خطای مناسب می‌دهد. store خالی یعنی ادمین."""
    existing = Barcode.objects.select_related("product").filter(code=code).first()
    if existing is None:
        return
    if existing.product_id == product.pk:
        raise CatalogValidationError("این بارکد قبلاً برای همین کالا ثبت شده است.")
    visible = store is None or CatalogProduct.objects.filter(
        visible_to_store_q(store), pk=existing.product_id
    ).exists()
    if visible:
        raise BarcodeBelongsToOtherProductError(
            f"این بارکد متعلق به کالای «{existing.product.name}» "
            f"(شناسه {existing.product_id}) است."
        )
    raise BarcodeAlreadyUsedError()


def _single_variant(product):
    """اگر کالا دقیقاً یک واریانت دارد همان را برمی‌گرداند، وگرنه None."""
    variants = list(product.variants.all()[:2])
    return variants[0] if len(variants) == 1 else None


def _attach(variant, barcode, *, primary=False):
    """بارکد را به واریانت وصل می‌کند. اولین بارکد هر واریانت خودکار اصلی است."""
    current = variant.variant_barcodes.filter(is_primary=True)
    has_primary = current.exists()
    if primary and has_primary:
        current.update(is_primary=False)
    return VariantBarcode.objects.create(
        variant=variant, barcode=barcode, is_primary=primary or not has_primary
    )


def _promote_first(variant_id):
    """بعد از برداشتن بارکد اصلی، اولین بارکد باقی‌مانده را اصلی می‌کند."""
    link = VariantBarcode.objects.filter(variant_id=variant_id).first()
    if link is not None:
        link.is_primary = True
        link.save(update_fields=["is_primary"])


@transaction.atomic
def add_barcode(*, actor, store, product, code, variant=None, is_primary=False):
    """بارکد جدید برای کالا. کالای تک‌واریانتی خودکار به واریانتش وصل می‌شود."""
    product = _lock_product(store, product.pk)
    code = normalize_barcode(code)
    if variant is not None and variant.product_id != product.pk:
        raise CatalogValidationError("این واریانت متعلق به این کالا نیست.")
    _check_code_free(store, product, code)
    try:
        with transaction.atomic():
            barcode = Barcode.objects.create(
                code=code, product=product, created_by=actor
            )
    except IntegrityError:
        # دو درخواست همزمان با یک بارکد
        raise BarcodeAlreadyUsedError() from None
    target = variant if variant is not None else _single_variant(product)
    if target is not None:
        _attach(target, barcode, primary=is_primary)
    log_event(
        action="catalog.barcode_added",
        actor=actor,
        store=store,
        target=barcode,
        metadata={
            "product_id": product.pk,
            "code": code,
            "variant_id": target.pk if target is not None else None,
        },
    )
    return barcode


@transaction.atomic
def link_barcode(*, actor, store, variant, barcode, is_primary=False):
    """بارکد موجود کالا را به یک واریانت همان کالا وصل می‌کند."""
    product, variant = _lock_variant(store, variant)
    barcode = Barcode.objects.get(pk=barcode.pk)
    if barcode.product_id != product.pk:
        raise CatalogValidationError("بارکد و واریانت باید متعلق به یک کالا باشند.")
    if VariantBarcode.objects.filter(variant=variant, barcode=barcode).exists():
        raise CatalogValidationError("این بارکد قبلاً به این واریانت وصل شده است.")
    link = _attach(variant, barcode, primary=is_primary)
    log_event(
        action="catalog.barcode_linked",
        actor=actor,
        store=store,
        target=variant,
        metadata={
            "product_id": product.pk,
            "code": barcode.code,
            "is_primary": link.is_primary,
        },
    )
    return link


@transaction.atomic
def unlink_barcode(*, actor, store, variant, barcode):
    """اتصال بارکد به واریانت را برمی‌دارد. خود بارکد روی کالا می‌ماند."""
    product, variant = _lock_variant(store, variant)
    link = VariantBarcode.objects.filter(variant=variant, barcode=barcode).first()
    if link is None:
        raise CatalogValidationError("این بارکد به این واریانت وصل نیست.")
    was_primary = link.is_primary
    link.delete()
    if was_primary:
        _promote_first(variant.pk)
    log_event(
        action="catalog.barcode_unlinked",
        actor=actor,
        store=store,
        target=variant,
        metadata={"product_id": product.pk, "code": barcode.code},
    )


@transaction.atomic
def remove_barcode(*, actor, store, barcode):
    """بارکد را کامل پاک می‌کند (برای اصلاح اشتباه تایپی)."""
    product = _lock_product(store, barcode.product_id)
    barcode = Barcode.objects.filter(pk=barcode.pk).first()
    if barcode is None:
        raise CatalogItemNotFoundError()
    code, barcode_id = barcode.code, barcode.pk
    primary_variant_ids = list(
        barcode.variant_links.filter(is_primary=True).values_list(
            "variant_id", flat=True
        )
    )
    barcode.delete()
    for variant_id in primary_variant_ids:
        _promote_first(variant_id)
    log_event(
        action="catalog.barcode_removed",
        actor=actor,
        store=store,
        target=product,
        metadata={"product_id": product.pk, "barcode_id": barcode_id, "code": code},
    )