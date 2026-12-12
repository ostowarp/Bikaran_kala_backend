"""Write operations of the platform identity and print settings."""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event

from .. import rules
from ..models import PlatformProfile
from ..services import PLATFORM_PROFILE_ID
from .selectors import get_platform_profile

PROFILE_UPDATED = "platform.profile_updated"
PRINT_SETTINGS_UPDATED = "platform.print_settings_updated"


@transaction.atomic
def update_platform_profile(*, actor, data):
    """Replace the identity of the platform and return it.

    Keys that are missing in data become empty, except the name which is
    required. The print configuration and the logo are not touched. The
    log has no field text.
    """
    try:
        values = rules.clean_platform_profile(**data)
    except rules.InvoiceRuleError as exc:
        raise ValidationError({"profile": [str(exc)]}) from exc
    row, _ = PlatformProfile.objects.update_or_create(
        pk=PLATFORM_PROFILE_ID, defaults=values
    )
    log_event(
        action=PROFILE_UPDATED, actor=actor, store=None, target=row
    )
    return get_platform_profile()


@transaction.atomic
def update_platform_print_config(*, actor, config):
    """Replace the print configuration and return the complete one.

    Keys that are not written take their default values. If there is no
    row yet, one is created with an empty name. Issued invoices keep
    their own snapshot and do not change. The log has no field text.
    """
    try:
        full_config = rules.validate_platform_print_config(config)
    except rules.InvoiceRuleError as exc:
        raise ValidationError({"config": [str(exc)]}) from exc
    row, _ = PlatformProfile.objects.update_or_create(
        pk=PLATFORM_PROFILE_ID, defaults={"print_config": full_config}
    )
    log_event(
        action=PRINT_SETTINGS_UPDATED, actor=actor, store=None, target=row
    )
    return full_config