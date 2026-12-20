"""Change the Tipax settings of the platform (admin only).

The password is plain text in the database but is never returned and
never logged. A new address or username can only be saved together
with the password, so the old password cannot be sent to a new place
by accident. An empty value means "not configured" and needs no
password.
"""

from urllib.parse import urlsplit

from django.db import transaction

from apps.core.audit import log_event
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import TipaxSettings

from .settings_selectors import SETTINGS_ID, get_tipax_settings

SETTINGS_UPDATED = "pricing.tipax_settings_updated"
URL_MAX_LENGTH = 300
USERNAME_MAX_LENGTH = 150
PASSWORD_MAX_LENGTH = 200
CHECKED_FIELDS = ("token_url", "api_base_url", "username")


def _is_plain_https(value):
    """True for an https address without user, query or fragment."""
    if not value.isascii() or any(ch.isspace() for ch in value):
        return False
    if "?" in value or "#" in value:
        return False
    try:
        parsed = urlsplit(value)
        parsed.port  # a bad port raises ValueError
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and "@" not in parsed.netloc
    )


def _clean_url(value, label):
    if not value:
        return ""
    if len(value) > URL_MAX_LENGTH or not _is_plain_https(value):
        raise PricingValidationError(
            f"{label} باید یک آدرس https ساده باشد یا خالی بماند."
        )
    return value


@transaction.atomic
def update_tipax_settings(
    *, actor, token_url, api_base_url, username, password=None
):
    """Replace the addresses and the username and return the settings.

    password=None means "keep the saved one". The change is logged
    only if something really changed.
    """
    new = {
        "token_url": _clean_url(token_url, "آدرس توکن"),
        "api_base_url": _clean_url(api_base_url, "آدرس سرویس"),
        "username": username,
    }
    row, _ = (
        TipaxSettings.objects.select_for_update()
        .get_or_create(pk=SETTINGS_ID)
    )
    changed = [
        name for name in CHECKED_FIELDS if getattr(row, name) != new[name]
    ]
    if password is None and any(new[name] for name in changed):
        raise PricingValidationError(
            "برای تغییر آدرس یا نام کاربری، رمز را هم بفرستید."
        )
    secret_changed = password is not None and password != row.password
    if not changed and not secret_changed:
        return get_tipax_settings()
    for name in changed:
        setattr(row, name, new[name])
    fields = list(changed)
    if secret_changed:
        row.password = password
        fields.append("password")
    row.save(update_fields=[*fields, "updated_at"])
    log_event(
        action=SETTINGS_UPDATED,
        actor=actor,
        target=row,
        metadata={
            "changed_fields": changed,
            "secret_changed": secret_changed,
        },
    )
    return get_tipax_settings()