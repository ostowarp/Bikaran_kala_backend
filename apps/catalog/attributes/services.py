import re
import uuid

from django.db import transaction
from django.utils import timezone


from apps.core.audit import log_event

from apps.catalog.common.service_helpers import  (
    _apply_changes,
    _check_changes,
    _optional_text,
    _plain,
    _require_text,
    _validate_slug,
)

from apps.catalog.exceptions import (
    CatalogValidationError,
    CodeAlreadyExistsError,
    DuplicateOptionError,
    ImmutableFieldError,
)
from apps.catalog.models import (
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



# ---------- ابزارهای کمکی ----------

def _validate_code(code):
    code = (code or "").strip()
    if not CODE_RE.match(code):
        raise CatalogValidationError(
            "کد باید انگلیسی کوچک باشد، با حرف شروع شود و فقط شامل حرف، عدد و _ باشد (۲ تا ۵۰ کاراکتر)."
        )
    return code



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

