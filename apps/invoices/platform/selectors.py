"""Read operations of the platform identity and print settings."""
from ..models import PlatformProfile
from ..rules import default_platform_config, merge_platform_defaults
from ..services import PLATFORM_PROFILE_ID

PROFILE_FIELDS = (
    "name",
    "address",
    "phone",
    "postal_code",
    "economic_code",
)


def _get_row():
    return PlatformProfile.objects.filter(pk=PLATFORM_PROFILE_ID).first()


def get_platform_profile():
    """Return the identity of the platform as a dict.

    If nothing is saved yet, every field is an empty string and no row
    is created. The logo is not part of the result.
    """
    row = _get_row()
    if row is None:
        return {field: "" for field in PROFILE_FIELDS}
    return {field: getattr(row, field) for field in PROFILE_FIELDS}


def get_platform_print_config():
    """Return the complete print configuration of online invoices.

    Keys that are not saved take their default values. If there is no
    row, the defaults are returned and no row is created.
    """
    row = _get_row()
    if row is None:
        return default_platform_config()
    return merge_platform_defaults(row.print_config)