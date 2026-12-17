"""Read the shipping settings of the whole platform."""

from apps.pricing.models import PlatformShippingSettings

SETTINGS_ID = 1
SETTINGS_FIELDS = ("default_amount_rial", "free_threshold_rial")


def get_shipping_settings():
    """Return both values as a dict.

    If nothing is saved yet, both values are None. Reading never
    creates the row.
    """
    row = PlatformShippingSettings.objects.filter(pk=SETTINGS_ID).first()
    if row is None:
        return {field: None for field in SETTINGS_FIELDS}
    return {field: getattr(row, field) for field in SETTINGS_FIELDS}