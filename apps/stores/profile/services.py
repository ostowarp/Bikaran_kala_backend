from django.db import transaction
from django.utils.text import slugify

from apps.catalog.common.images import LOGO_MAX_BYTES, clean_image
from apps.core.audit import log_event

from apps.stores.exceptions import SellerRequiredError, StoreSlugAlreadyExistsError
from apps.stores.models import Store, StoreStatus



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
def create_store(
    *,
    user,
    name,
    phone_number,
    slug=None,
    address="",
    province="",
    city="",
    postal_code="",
):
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
        province=province,
        city=city,
        postal_code=postal_code,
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


PROFILE_FIELDS = (
    "name",
    "phone_number",
    "address",
    "province",
    "city",
    "postal_code",
    "description",
    "business_category",
)


@transaction.atomic
def update_store(*, actor, store, logo=None, remove_logo=False, **changes):
    """به‌روزرسانی پروفایل فروشگاه. وضعیت فقط از طریق ادمین تغییر می‌کند."""
    unknown = set(changes) - set(PROFILE_FIELDS)
    if unknown:
        raise ValueError(f"Unknown store fields: {sorted(unknown)}")
    if logo is not None and remove_logo:
        raise ValueError("logo and remove_logo cannot be used together")
    if logo is not None:
        logo = clean_image(logo, max_bytes=LOGO_MAX_BYTES, label="لوگو")

    changed = []
    for field, value in changes.items():
        if getattr(store, field) != value:
            setattr(store, field, value)
            changed.append(field)

    old_logo_name = ""
    storage = store.logo.storage
    if logo is not None:
        old_logo_name = store.logo.name
        store.logo.save(logo.name, logo, save=False)
        changed.append("logo")
    elif remove_logo and store.logo:
        old_logo_name = store.logo.name
        store.logo = ""
        changed.append("logo")

    if not changed:
        return store

    store.save(update_fields=[*changed, "updated_at"])
    if old_logo_name:
        transaction.on_commit(lambda: storage.delete(old_logo_name))
    log_event(
        action="store.profile_updated",
        actor=actor,
        store=store,
        target=store,
        metadata={"changed": sorted(changed)},
    )
    return store
