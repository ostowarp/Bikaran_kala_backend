from django.db import transaction
from django.db.models import Max

from apps.catalog.common.images import PRODUCT_IMAGE_MAX_BYTES, clean_image
from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import ProductImage
from apps.catalog.products.variant_services import _lock_product
from apps.core.audit import log_event


@transaction.atomic
def add_image(*, actor, store, product, image, variant=None):
    """عکس جدید به کالا اضافه می‌کند. store خالی یعنی ادمین.

    عکس اول کالا خودکار اصلی می‌شود.
    """
    product = _lock_product(store, product.pk)
    existing = ProductImage.objects.filter(product=product)
    count = existing.count()
    if count >= ProductImage.MAX_PER_PRODUCT:
        raise CatalogValidationError(
            f"هر کالا حداکثر {ProductImage.MAX_PER_PRODUCT} تصویر می‌تواند داشته باشد."
        )
    if variant is not None and variant.product_id != product.pk:
        raise CatalogValidationError("این واریانت متعلق به این کالا نیست.")
    image = clean_image(image, max_bytes=PRODUCT_IMAGE_MAX_BYTES, label="تصویر")
    last_order = existing.aggregate(last=Max("sort_order"))["last"]
    created = ProductImage.objects.create(
        product=product,
        variant=variant,
        image=image,
        is_main=count == 0,
        sort_order=0 if last_order is None else last_order + 1,
    )
    log_event(
        action="catalog.product_image_added",
        actor=actor,
        target=product,
        metadata={
            "image_id": created.pk,
            "variant_id": variant.pk if variant is not None else None,
            "is_main": created.is_main,
        },
    )
    return created


def _fresh_image(image):
    try:
        return ProductImage.objects.get(pk=image.pk)
    except ProductImage.DoesNotExist:
        raise CatalogItemNotFoundError("تصویر پیدا نشد.")


@transaction.atomic
def delete_image(*, actor, store, image):
    """عکس را حذف می‌کند. اگر اصلی بود، قدیمی‌ترین عکس باقی‌مانده اصلی می‌شود.

    فایل فقط بعد از موفقیت تراکنش از دیسک پاک می‌شود.
    """
    product = _lock_product(store, image.product_id)
    image = _fresh_image(image)
    was_main = image.is_main
    image_id = image.pk
    file_name = image.image.name
    storage = image.image.storage
    image.delete()
    new_main_id = None
    if was_main:
        new_main = ProductImage.objects.filter(product=product).first()
        if new_main is not None:
            new_main.is_main = True
            new_main.save(update_fields=["is_main"])
            new_main_id = new_main.pk
    if file_name:
        transaction.on_commit(lambda: storage.delete(file_name))
    log_event(
        action="catalog.product_image_deleted",
        actor=actor,
        target=product,
        metadata={
            "image_id": image_id,
            "was_main": was_main,
            "new_main_id": new_main_id,
        },
    )


@transaction.atomic
def set_main_image(*, actor, store, image):
    """عکس را اصلی می‌کند. اگر همین الان اصلی است، کاری نمی‌کند."""
    product = _lock_product(store, image.product_id)
    image = _fresh_image(image)
    if image.is_main:
        return image
    # اول اصلی قبلی خاموش می‌شود تا قید «یک عکس اصلی» نشکند
    ProductImage.objects.filter(product=product, is_main=True).update(is_main=False)
    image.is_main = True
    image.save(update_fields=["is_main"])
    log_event(
        action="catalog.product_image_main_changed",
        actor=actor,
        target=product,
        metadata={"image_id": image.pk},
    )
    return image