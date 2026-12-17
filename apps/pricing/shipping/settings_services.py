"""Change the shipping settings of the platform (admin only)."""

from django.db import transaction

from apps.core.audit import log_event
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import PlatformShippingSettings

from .services import AMOUNT_LIMIT
from .settings_selectors import SETTINGS_ID, get_shipping_settings

SETTINGS_UPDATED = "pricing.shipping_settings_updated"


def _clean_optional_amount(value, label, minimum):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise PricingValidationError(
            f"{label} باید عدد صحیح (به ریال) یا خالی باشد."
        )
    if not minimum <= value <= AMOUNT_LIMIT:
        raise PricingValidationError(
            f"{label} باید بین {minimum} و {AMOUNT_LIMIT} ریال باشد."
        )
    return value


@transaction.atomic
def update_shipping_settings(
    *, actor, default_amount_rial, free_threshold_rial
):
    """Replace both values and return them.

    None clears a value. The change is logged only if something
    really changed.
    """
    cleaned = {
        "default_amount_rial": _clean_optional_amount(
            default_amount_rial, "مبلغ پیش‌فرض ارسال", 0
        ),
        "free_threshold_rial": _clean_optional_amount(
            free_threshold_rial, "آستانهٔ ارسال رایگان", 1
        ),
    }
    row, _ = (
        PlatformShippingSettings.objects.select_for_update()
        .get_or_create(pk=SETTINGS_ID)
    )
    diff = {
        field: {"from": getattr(row, field), "to": value}
        for field, value in cleaned.items()
        if getattr(row, field) != value
    }
    if diff:
        for field in diff:
            setattr(row, field, cleaned[field])
        row.save(update_fields=[*diff, "updated_at"])
        log_event(
            action=SETTINGS_UPDATED,
            actor=actor,
            target=row,
            metadata={"changes": diff},
        )
    return get_shipping_settings()