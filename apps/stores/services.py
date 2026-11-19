from django.db import transaction
from django.utils.text import slugify

from apps.core.audit import log_event
from apps.sellers.models import SellerStatus

from .exceptions import (
    InvalidStoreTransitionError,
    SellerNotActiveError,
    SellerRequiredError,
    StoreReasonRequiredError,
    StoreSlugAlreadyExistsError,
)
from .models import Store, StoreStatus

# از هر وضعیت به کدام وضعیت‌ها می‌شود رفت
ALLOWED_STORE_TRANSITIONS = {
    StoreStatus.PENDING: {StoreStatus.ACTIVE, StoreStatus.SUSPENDED},
    StoreStatus.ACTIVE: {StoreStatus.SUSPENDED},
    StoreStatus.SUSPENDED: {StoreStatus.ACTIVE},
}


def generate_unique_slug(name):
    """اگر کاربر اسلاگ وارد نکرده باشد، از نام فروشگاه یک اسلاگ یکتا می‌سازد."""
    base_slug = slugify(name, allow_unicode=True) or "store"
    slug = base_slug
    counter = 1
    while Store.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1
    return slug


@transaction.atomic
def create_store(*, user, name, phone_number, slug=None, address=""):
    """ساخت فروشگاه جدید برای کاربر جاری."""
    if not hasattr(user, "seller"):
        raise SellerRequiredError()

    if slug:
        slug = slugify(slug, allow_unicode=True)
        if Store.objects.filter(slug=slug).exists():
            raise StoreSlugAlreadyExistsError()
    else:
        slug = generate_unique_slug(name)

    store = Store.objects.create(
        seller=user.seller,
        name=name,
        slug=slug,
        phone_number=phone_number,
        address=address,
        status=StoreStatus.PENDING,
    )
    log_event(
        action="store.created",
        actor=user,
        store=store,
        target=store,
        metadata={"name": store.name, "slug": store.slug},
    )
    return store


@transaction.atomic
def update_store(*, store, **fields):
    """به‌روزرسانی اطلاعات فروشگاه (نام، تلفن، آدرس). وضعیت فقط از طریق ادمین تغییر می‌کند."""
    allowed_fields = {"name", "phone_number", "address"}
    for field, value in fields.items():
        if field in allowed_fields:
            setattr(store, field, value)
    store.save()
    return store


@transaction.atomic
def change_store_status(*, store, new_status, reason="", actor=None):
    """تغییر وضعیت فروشگاه توسط ادمین طبق ماشین وضعیت."""
    store = (
        Store.objects.select_for_update()
        .select_related("seller")
        .get(pk=store.pk)
    )
    old_status = store.status
    reason = (reason or "").strip()

    if new_status not in ALLOWED_STORE_TRANSITIONS.get(old_status, set()):
        raise InvalidStoreTransitionError(f"{old_status} -> {new_status}")

    if new_status == StoreStatus.ACTIVE and store.seller.status != SellerStatus.ACTIVE:
        raise SellerNotActiveError()

    if new_status == StoreStatus.SUSPENDED and not reason:
        raise StoreReasonRequiredError()

    store.status = new_status
    store.status_reason = reason
    store.save(update_fields=["status", "status_reason", "updated_at"])

    metadata = {"old_status": old_status, "new_status": new_status}
    if reason:
        metadata["reason"] = reason

    log_event(
        action="store.status_changed",
        actor=actor,
        store=store,
        target=store,
        metadata=metadata,
    )
    return store