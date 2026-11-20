import re
import uuid

from django.db import transaction
from django.utils import timezone


from apps.core.audit import log_event

from .exceptions import (
    CatalogValidationError,
    CodeAlreadyExistsError,
    DuplicateOptionError,
    ImmutableFieldError,
)
from .models import (
    Attribute,
    AttributeOption,
    Brand,
    BrandRequest,
    Category,
    CategoryAttribute,
    Unit,
)

CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")
OPTION_VALUE_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,49}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

UNIT_EDITABLE = {"name", "symbol", "allows_decimal", "sort_order", "is_active"}
UNIT_IMMUTABLE = {"code"}
ATTRIBUTE_EDITABLE = {"name", "unit", "help_text", "sort_order", "is_active"}
ATTRIBUTE_IMMUTABLE = {"code", "value_type"}
OPTION_EDITABLE = {"label", "color_code", "sort_order", "is_active"}
OPTION_IMMUTABLE = {"value", "attribute"}

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CATEGORY_EDITABLE = {
    "parent", "name", "slug", "icon", "description", "sort_order",
    "seo_title", "seo_description", "seo_keywords", "noindex",
    "is_active", "show_in_menu", "is_featured", "default_unit",
}
CATEGORY_IMMUTABLE = set()
CATEGORY_TEXT_LIMITS = {
    "icon": ("آیکون", 50),
    "seo_title": ("عنوان سئو", 120),
    "seo_description": ("توضیح سئو", 300),
    "seo_keywords": ("کلیدواژه‌های سئو", 255),
}


# ---------- ابزارهای کمکی ----------

def _validate_code(code):
    code = (code or "").strip()
    if not CODE_RE.match(code):
        raise CatalogValidationError(
            "کد باید انگلیسی کوچک باشد، با حرف شروع شود و فقط شامل حرف، عدد و _ باشد (۲ تا ۵۰ کاراکتر)."
        )
    return code


def _require_text(value, label, max_length):
    value = (value or "").strip()
    if not value:
        raise CatalogValidationError(f"{label} نباید خالی باشد.")
    if len(value) > max_length:
        raise CatalogValidationError(f"{label} نباید بیشتر از {max_length} کاراکتر باشد.")
    return value


def _optional_text(value, label, max_length):
    value = (value or "").strip()
    if len(value) > max_length:
        raise CatalogValidationError(f"{label} نباید بیشتر از {max_length} کاراکتر باشد.")
    return value


def _check_changes(changes, editable, immutable):
    for key in changes:
        if key in immutable:
            raise ImmutableFieldError(f"فیلد «{key}» بعد از ساخت قابل تغییر نیست.")
        if key not in editable:
            raise CatalogValidationError(f"فیلد «{key}» مجاز نیست.")


def _plain(value):
    """تبدیل مقدار به چیزی که در JSON لاگ جا شود."""
    if isinstance(value, Unit):
        return value.code
    if isinstance(value, Category):
        return value.slug
    return value

def _apply_changes(instance, changes):
    """تغییرها را روی شیء اعمال می‌کند و فهرست فیلدهای واقعاً تغییرکرده را برمی‌گرداند."""
    changed = {}
    for field, new_value in changes.items():
        old_value = getattr(instance, field)
        if old_value != new_value:
            setattr(instance, field, new_value)
            changed[field] = [_plain(old_value), _plain(new_value)]
    if changed:
        instance.save(update_fields=[*changed.keys(), "updated_at"])
    return changed


def _check_unit_for_type(value_type, unit):
    if unit is None:
        return
    if value_type not in Attribute.UNIT_TYPES:
        raise CatalogValidationError("این نوع ویژگی نمی‌تواند واحد داشته باشد.")
    if not unit.is_active:
        raise CatalogValidationError("واحد انتخاب‌شده غیرفعال است.")


# ---------- واحد ----------

@transaction.atomic
def create_unit(*, actor, code, name, symbol="", allows_decimal=True, sort_order=0):
    code = _validate_code(code)
    name = _require_text(name, "نام واحد", 100)
    symbol = _optional_text(symbol, "نماد واحد", 20)
    if Unit.objects.filter(code=code).exists():
        raise CodeAlreadyExistsError()
    unit = Unit.objects.create(
        code=code,
        name=name,
        symbol=symbol,
        allows_decimal=allows_decimal,
        sort_order=sort_order,
    )
    log_event(
        action="catalog.unit_created",
        actor=actor,
        target=unit,
        metadata={"code": unit.code, "name": unit.name},
    )
    return unit


@transaction.atomic
def update_unit(*, actor, unit, **changes):
    _check_changes(changes, UNIT_EDITABLE, UNIT_IMMUTABLE)
    if "name" in changes:
        changes["name"] = _require_text(changes["name"], "نام واحد", 100)
    if "symbol" in changes:
        changes["symbol"] = _optional_text(changes["symbol"], "نماد واحد", 20)
    changed = _apply_changes(unit, changes)
    if changed:
        log_event(
            action="catalog.unit_updated",
            actor=actor,
            target=unit,
            metadata={"code": unit.code, "changed": changed},
        )
    return unit


# ---------- ویژگی ----------

@transaction.atomic
def create_attribute(
    *, actor, code, name, value_type, unit=None, help_text="", sort_order=0
):
    code = _validate_code(code)
    name = _require_text(name, "نام ویژگی", 100)
    help_text = _optional_text(help_text, "راهنما", 255)
    if value_type not in Attribute.ValueType.values:
        raise CatalogValidationError("نوع ویژگی معتبر نیست.")
    _check_unit_for_type(value_type, unit)
    if Attribute.objects.filter(code=code).exists():
        raise CodeAlreadyExistsError()
    attribute = Attribute.objects.create(
        code=code,
        name=name,
        value_type=value_type,
        unit=unit,
        help_text=help_text,
        sort_order=sort_order,
    )
    log_event(
        action="catalog.attribute_created",
        actor=actor,
        target=attribute,
        metadata={"code": attribute.code, "value_type": attribute.value_type},
    )
    return attribute


@transaction.atomic
def update_attribute(*, actor, attribute, **changes):
    _check_changes(changes, ATTRIBUTE_EDITABLE, ATTRIBUTE_IMMUTABLE)
    if "name" in changes:
        changes["name"] = _require_text(changes["name"], "نام ویژگی", 100)
    if "help_text" in changes:
        changes["help_text"] = _optional_text(changes["help_text"], "راهنما", 255)
    if "unit" in changes:
        _check_unit_for_type(attribute.value_type, changes["unit"])
    changed = _apply_changes(attribute, changes)
    if changed:
        log_event(
            action="catalog.attribute_updated",
            actor=actor,
            target=attribute,
            metadata={"code": attribute.code, "changed": changed},
        )
    return attribute


# ---------- گزینهٔ ویژگی ----------

def _clean_color(attribute, color_code):
    color_code = (color_code or "").strip()
    if attribute.value_type == Attribute.ValueType.COLOR:
        if not COLOR_RE.match(color_code):
            raise CatalogValidationError("برای ویژگی رنگ، کد رنگ به شکل #RRGGBB لازم است.")
        return color_code.upper()
    if color_code:
        raise CatalogValidationError("کد رنگ فقط برای ویژگی از نوع رنگ مجاز است.")
    return ""


@transaction.atomic
def create_option(*, actor, attribute, label, value="", color_code="", sort_order=0):
    if not attribute.is_active:
        raise CatalogValidationError("این ویژگی غیرفعال است.")
    if attribute.value_type not in Attribute.OPTION_TYPES:
        raise CatalogValidationError("این نوع ویژگی گزینه ندارد.")
    label = _require_text(label, "عنوان گزینه", 100)
    value = (value or "").strip()
    if not value:
        value = f"opt_{uuid.uuid4().hex[:12]}"
    elif not OPTION_VALUE_RE.match(value):
        raise CatalogValidationError(
            "مقدار گزینه باید انگلیسی کوچک یا عدد باشد و فقط _ مجاز است (حداکثر ۵۰ کاراکتر)."
        )
    color_code = _clean_color(attribute, color_code)

    existing = AttributeOption.objects.filter(attribute=attribute)
    if existing.filter(label=label).exists() or existing.filter(value=value).exists():
        raise DuplicateOptionError()

    option = AttributeOption.objects.create(
        attribute=attribute,
        label=label,
        value=value,
        color_code=color_code,
        sort_order=sort_order,
    )
    log_event(
        action="catalog.option_created",
        actor=actor,
        target=option,
        metadata={"attribute": attribute.code, "value": option.value, "label": option.label},
    )
    return option


@transaction.atomic
def update_option(*, actor, option, **changes):
    _check_changes(changes, OPTION_EDITABLE, OPTION_IMMUTABLE)
    if "label" in changes:
        changes["label"] = _require_text(changes["label"], "عنوان گزینه", 100)
        clash = (
            AttributeOption.objects.filter(attribute=option.attribute, label=changes["label"])
            .exclude(pk=option.pk)
            .exists()
        )
        if clash:
            raise DuplicateOptionError()
    if "color_code" in changes:
        changes["color_code"] = _clean_color(option.attribute, changes["color_code"])
    changed = _apply_changes(option, changes)
    if changed:
        log_event(
            action="catalog.option_updated",
            actor=actor,
            target=option,
            metadata={
                "attribute": option.attribute.code,
                "value": option.value,
                "changed": changed,
            },
        )
    return option


# ---------- دسته‌بندی سراسری ----------


def _validate_slug(slug):
    slug = (slug or "").strip()
    if not slug or len(slug) > 100 or not SLUG_RE.match(slug):
        raise CatalogValidationError(
            "نامک باید انگلیسی کوچک باشد و فقط شامل حرف، عدد و خط تیره (بین کلمات) باشد."
        )
    return slug


def _clean_category_values(values):
    cleaned = dict(values)
    if "name" in cleaned:
        cleaned["name"] = _require_text(cleaned["name"], "نام دسته", 100)
    if "slug" in cleaned:
        cleaned["slug"] = _validate_slug(cleaned["slug"])
    for field, (label, limit) in CATEGORY_TEXT_LIMITS.items():
        if field in cleaned:
            cleaned[field] = _optional_text(cleaned[field], label, limit)
    if "description" in cleaned:
        cleaned["description"] = (cleaned["description"] or "").strip()
    return cleaned


def _category_depth(category):
    """عمق دسته: ریشه = ۱."""
    depth = 1
    node = category.parent
    while node is not None:
        depth += 1
        node = node.parent
    return depth


def _subtree_height(category):
    """ارتفاع شاخهٔ زیر دسته (خود دسته هم شمرده می‌شود؛ برگ = ۱)."""
    height = 1
    level = [category.pk]
    while True:
        level = list(
            Category.objects.filter(parent_id__in=level).values_list("pk", flat=True)
        )
        if not level:
            return height
        height += 1
        if height > Category.MAX_DEPTH + 1:
            return height


def _check_parent(parent, *, category=None):
    if parent is None:
        return
    if category is not None:
        node = parent
        while node is not None:
            if node.pk == category.pk:
                raise CatalogValidationError(
                    "دسته نمی‌تواند زیرمجموعهٔ خودش یا زیرشاخه‌هایش باشد."
                )
            node = node.parent
    own_height = _subtree_height(category) if category is not None else 1
    if _category_depth(parent) + own_height > Category.MAX_DEPTH:
        raise CatalogValidationError(
            f"دسته‌بندی حداکثر {Category.MAX_DEPTH} سطح می‌تواند داشته باشد."
        )


def _check_sibling_name(name, parent, *, exclude_pk=None):
    clash = Category.objects.filter(parent=parent, name=name)
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise CatalogValidationError("در این والد، دسته‌ای با همین نام وجود دارد.")


def _check_slug_free(slug, *, exclude_pk=None):
    clash = Category.objects.filter(slug=slug)
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise CodeAlreadyExistsError("این نامک قبلاً استفاده شده است.")


def _check_default_unit(unit):
    if unit is not None and not unit.is_active:
        raise CatalogValidationError("واحد انتخاب‌شده غیرفعال است.")


@transaction.atomic
def create_category(
    *,
    actor,
    name,
    slug,
    parent=None,
    icon="",
    description="",
    sort_order=0,
    seo_title="",
    seo_description="",
    seo_keywords="",
    noindex=False,
    is_active=True,
    show_in_menu=False,
    is_featured=False,
    default_unit=None,
):
    values = _clean_category_values(
        {
            "name": name,
            "slug": slug,
            "icon": icon,
            "description": description,
            "seo_title": seo_title,
            "seo_description": seo_description,
            "seo_keywords": seo_keywords,
        }
    )
    _check_parent(parent)
    _check_sibling_name(values["name"], parent)
    _check_slug_free(values["slug"])
    _check_default_unit(default_unit)
    category = Category.objects.create(
        parent=parent,
        sort_order=sort_order,
        noindex=noindex,
        is_active=is_active,
        show_in_menu=show_in_menu,
        is_featured=is_featured,
        default_unit=default_unit,
        **values,
    )
    log_event(
        action="catalog.category_created",
        actor=actor,
        target=category,
        metadata={
            "slug": category.slug,
            "name": category.name,
            "parent": parent.slug if parent else None,
        },
    )
    return category


@transaction.atomic
def update_category(*, actor, category, **changes):
    _check_changes(changes, CATEGORY_EDITABLE, CATEGORY_IMMUTABLE)
    changes = _clean_category_values(changes)

    new_parent = changes["parent"] if "parent" in changes else category.parent
    new_name = changes.get("name", category.name)
    
    if "parent" in changes:
        _check_parent(new_parent, category=category)
        _check_attribute_conflicts_on_move(category, new_parent)
        
    if "parent" in changes or "name" in changes:
        _check_sibling_name(new_name, new_parent, exclude_pk=category.pk)
    if "slug" in changes:
        _check_slug_free(changes["slug"], exclude_pk=category.pk)
    if "default_unit" in changes:
        _check_default_unit(changes["default_unit"])

    changed = _apply_changes(category, changes)
    if changed:
        log_event(
            action="catalog.category_updated",
            actor=actor,
            target=category,
            metadata={"slug": category.slug, "changed": changed},
        )
    return category

def _ancestor_ids(category):
    """شناسهٔ همهٔ والدهای دسته (بدون خودش)."""
    ids = []
    node = category.parent
    while node is not None:
        ids.append(node.pk)
        node = node.parent
    return ids


def _descendant_ids(category):
    """شناسهٔ همهٔ نوادگان دسته (بدون خودش)."""
    result = []
    level = [category.pk]
    while level:
        level = list(
            Category.objects.filter(parent_id__in=level).values_list("pk", flat=True)
        )
        result.extend(level)
    return result


def _check_attribute_conflicts_on_move(category, new_parent):
    """با جابه‌جایی، ویژگی تکراری بین والدهای جدید و شاخهٔ این دسته نباید پیش بیاید."""
    if new_parent is None:
        return
    above = [new_parent.pk, *_ancestor_ids(new_parent)]
    below = [category.pk, *_descendant_ids(category)]
    above_attrs = set(
        CategoryAttribute.objects.filter(category_id__in=above).values_list(
            "attribute_id", flat=True
        )
    )
    below_attrs = set(
        CategoryAttribute.objects.filter(category_id__in=below).values_list(
            "attribute_id", flat=True
        )
    )
    clash = above_attrs & below_attrs
    if clash:
        codes = sorted(
            Attribute.objects.filter(pk__in=clash).values_list("code", flat=True)
        )
        raise CatalogValidationError(
            "با این جابه‌جایی ویژگی تکراری در شاخه ایجاد می‌شود: " + "، ".join(codes)
        )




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
    *, actor, name, slug, logo_url="", short_description="", website="", is_active=True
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
    brand = Brand.objects.create(is_active=is_active, **values)
    log_event(
        action="catalog.brand_created",
        actor=actor,
        target=brand,
        metadata={"slug": brand.slug, "name": brand.name},
    )
    return brand




@transaction.atomic
def update_brand(*, actor, brand, **changes):
    _check_changes(changes, BRAND_EDITABLE, set())
    changes = _clean_brand_values(changes)
    _check_brand_unique(
        changes.get("name", brand.name),
        changes.get("slug", brand.slug),
        exclude_pk=brand.pk,
    )
    changed = _apply_changes(brand, changes)
    if changed:
        log_event(
            action="catalog.brand_updated",
            actor=actor,
            target=brand,
            metadata={"slug": brand.slug, "changed": changed},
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
    *, actor, store, proposed_name, logo_url="", short_description="", website=""
):
    proposed_name = _require_text(proposed_name, "نام پیشنهادی برند", 100)
    logo_url = _optional_text(logo_url, "آدرس لوگو", 500)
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

    brand_request = BrandRequest.objects.create(
        store=store,
        requested_by=actor,
        proposed_name=proposed_name,
        logo_url=logo_url,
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
