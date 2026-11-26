import re

from apps.catalog.exceptions import CatalogValidationError, ImmutableFieldError
from apps.catalog.models import Brand, Category, Unit

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")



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
    if isinstance(value, Brand):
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



def _validate_slug(slug):
    slug = (slug or "").strip()
    if not slug or len(slug) > 100 or not SLUG_RE.match(slug):
        raise CatalogValidationError(
            "نامک باید انگلیسی کوچک باشد و فقط شامل حرف، عدد و خط تیره (بین کلمات) باشد."
        )
    return slug
