import uuid
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.catalog.common.images import LOGO_MAX_BYTES, clean_image
from apps.catalog.common.service_helpers import (
    _apply_changes,
    _check_changes,
    _optional_text,
    _require_text,
    _validate_slug,
)
from apps.catalog.exceptions import CatalogValidationError, CodeAlreadyExistsError
from apps.catalog.models import Brand, BrandRequest
from apps.core.audit import log_event




# ---------- برند ----------


BRAND_EDITABLE = {"name", "slug", "logo_url", "short_description", "website", "is_active"}
BRAND_TEXT_LIMITS = {
    "logo_url": ("آدرس لوگو", 500),
    "short_description": ("توضیح کوتاه", 255),
    "website": ("وب‌سایت", 255),
}




def _clean_brand_values(values):
    cleaned = dict(values)
    if "name" in cleaned:
        cleaned["name"] = _require_text(cleaned["name"], "نام برند", 100)
    if "slug" in cleaned:
        cleaned["slug"] = _validate_slug(cleaned["slug"])
    for field, (label, limit) in BRAND_TEXT_LIMITS.items():
        if field in cleaned:
            cleaned[field] = _optional_text(cleaned[field], label, limit)
    return cleaned




def _check_brand_unique(name, slug, *, exclude_pk=None):
    qs = Brand.objects.all()
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    if qs.filter(name=name).exists():
        raise CatalogValidationError("برندی با این نام قبلاً ثبت شده است.")
    if qs.filter(slug=slug).exists():
        raise CodeAlreadyExistsError("این نامک قبلاً استفاده شده است.")




@transaction.atomic
def create_brand(
    *, actor, name, slug, logo_url="", short_description="", website="", is_active=True, logo=None
):
    values = _clean_brand_values(
        {
            "name": name,
            "slug": slug,
            "logo_url": logo_url,
            "short_description": short_description,
            "website": website,
        }
    )
    _check_brand_unique(values["name"], values["slug"])
    if logo is not None:
        logo = clean_image(logo, max_bytes=LOGO_MAX_BYTES, label="لوگو")
    brand = Brand.objects.create(is_active=is_active, logo=logo or "", **values)
    log_event(
        action="catalog.brand_created",
        actor=actor,
        target=brand,
        metadata={"slug": brand.slug, "name": brand.name},
    )
    return brand




def _replace_logo(brand, logo):
    """لوگوی جدید را ذخیره می‌کند؛ فایل قدیمی بعد از موفقیت تراکنش پاک می‌شود."""
    old_name = brand.logo.name
    storage = brand.logo.storage
    brand.logo.save(logo.name, logo, save=False)
    brand.save(update_fields=["logo"])
    if old_name:
        transaction.on_commit(lambda: storage.delete(old_name))


@transaction.atomic
def update_brand(*, actor, brand, **changes):
    logo = changes.pop("logo", None)
    _check_changes(changes, BRAND_EDITABLE, set())
    changes = _clean_brand_values(changes)
    _check_brand_unique(
        changes.get("name", brand.name),
        changes.get("slug", brand.slug),
        exclude_pk=brand.pk,
    )
    if logo is not None:
        logo = clean_image(logo, max_bytes=LOGO_MAX_BYTES, label="لوگو")
    changed = _apply_changes(brand, changes)
    logo_replaced = logo is not None
    if logo_replaced:
        _replace_logo(brand, logo)
    if changed or logo_replaced:
        log_event(
            action="catalog.brand_updated",
            actor=actor,
            target=brand,
            metadata={
                "slug": brand.slug,
                "changed": changed,
                "logo_replaced": logo_replaced,
            },
        )
    return brand




# ---------- درخواست برند ----------


def _lock_pending_request(brand_request):
    """درخواست را قفل می‌کند و مطمئن می‌شود هنوز در انتظار بررسی است."""
    locked = BrandRequest.objects.select_for_update().get(pk=brand_request.pk)
    if locked.status != BrandRequest.Status.PENDING:
        raise CatalogValidationError("این درخواست قبلاً بررسی شده است.")
    return locked




@transaction.atomic
def create_brand_request(
    *, actor, store, proposed_name, logo=None, short_description="", website=""
):
    proposed_name = _require_text(proposed_name, "نام پیشنهادی برند", 100)
    short_description = _optional_text(short_description, "توضیح کوتاه", 255)
    website = _optional_text(website, "وب‌سایت", 255)

    if Brand.objects.filter(name=proposed_name).exists():
        raise CatalogValidationError("این برند از قبل در کاتالوگ وجود دارد.")
    already_pending = BrandRequest.objects.filter(
        store=store,
        proposed_name=proposed_name,
        status=BrandRequest.Status.PENDING,
    ).exists()
    if already_pending:
        raise CatalogValidationError("درخواست در انتظار بررسی برای این برند وجود دارد.")

    if logo is not None:
        logo = clean_image(logo, max_bytes=LOGO_MAX_BYTES, label="لوگو")

    brand_request = BrandRequest.objects.create(
        store=store,
        requested_by=actor,
        proposed_name=proposed_name,
        logo=logo or "",
        short_description=short_description,
        website=website,
    )
    log_event(
        action="catalog.brand_request_created",
        actor=actor,
        target=brand_request,
        metadata={"store_id": store.pk, "proposed_name": proposed_name},
    )
    return brand_request



def _copy_logo(source):
    """از فایل لوگوی درخواست یک نسخهٔ مستقل می‌سازد (خالی ⇒ رشتهٔ خالی)."""
    if not source:
        return ""
    with source.open("rb") as handle:
        content = handle.read()
    extension = Path(source.name).suffix.lower()
    return ContentFile(content, name=f"{uuid.uuid4().hex}{extension}")



@transaction.atomic
def approve_brand_request(*, actor, brand_request, slug, name=None):
    brand_request = _lock_pending_request(brand_request)
    name = _require_text(name or brand_request.proposed_name, "نام برند", 100)
    slug = _validate_slug(slug)
    _check_brand_unique(name, slug)

    brand = Brand.objects.create(
        name=name,
        slug=slug,
        logo_url=brand_request.logo_url,
        logo=_copy_logo(brand_request.logo),
        short_description=brand_request.short_description,
        website=brand_request.website,
    )
    brand_request.status = BrandRequest.Status.APPROVED
    brand_request.reviewed_by = actor
    brand_request.reviewed_at = timezone.now()
    brand_request.brand = brand
    brand_request.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "brand", "updated_at"]
    )
    log_event(
        action="catalog.brand_request_approved",
        actor=actor,
        target=brand_request,
        metadata={"brand_slug": brand.slug, "brand_name": brand.name},
    )
    return brand_request




@transaction.atomic
def reject_brand_request(*, actor, brand_request, reason):
    brand_request = _lock_pending_request(brand_request)
    reason = _require_text(reason, "دلیل رد", 255)

    brand_request.status = BrandRequest.Status.REJECTED
    brand_request.reviewed_by = actor
    brand_request.reviewed_at = timezone.now()
    brand_request.rejection_reason = reason
    brand_request.save(
        update_fields=[
            "status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"
        ]
    )
    log_event(
        action="catalog.brand_request_rejected",
        actor=actor,
        target=brand_request,
        metadata={"proposed_name": brand_request.proposed_name, "reason": reason},
    )
    return brand_request
