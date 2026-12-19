"""Read the Tipax settings for the admin API.

The password is never returned. Only a flag tells if one is saved.
"""

from apps.pricing.models import TipaxSettings

SETTINGS_ID = 1


def _cache_is_current(row):
    """True if the cache was read from the address that is set now."""
    return bool(
        row.synced_at is not None
        and row.api_base_url
        and row.synced_base_url == row.api_base_url
    )


def get_tipax_settings():
    """Return the settings as a dict. Reading never creates the row."""
    row = TipaxSettings.objects.filter(pk=SETTINGS_ID).first()
    if row is None:
        row = TipaxSettings()
    return {
        "token_url": row.token_url,
        "api_base_url": row.api_base_url,
        "username": row.username,
        "has_password": bool(row.password),
        "synced_base_url": row.synced_base_url,
        "synced_at": row.synced_at,
        "cache_is_current": _cache_is_current(row),
    }