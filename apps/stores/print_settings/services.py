from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event
from apps.stores.models import StorePrintSettings

from .rules import MAX_CONFIG_BYTES, config_size_bytes, merge_with_defaults

PRINT_SETTINGS_UPDATED = "store.print_settings_updated"


@transaction.atomic
def update_print_settings(*, actor, store, config):
    """تنظیمات چاپ را کامل جایگزین می‌کند و config کامل را برمی‌گرداند.

    کلیدهای ننوشته مقدار پیش‌فرض می‌گیرند. اگر حجم بیش از حد مجاز باشد،
    چیزی ذخیره نمی‌شود. در لاگ فقط شناسه می‌آید، نه متن‌ها.
    """
    full_config = merge_with_defaults(config)
    if config_size_bytes(full_config) > MAX_CONFIG_BYTES:
        raise ValidationError(
            {"config": ["حجم تنظیمات چاپ بیش از حد مجاز است."]}
        )
    StorePrintSettings.objects.update_or_create(
        store=store, defaults={"config": full_config}
    )
    log_event(
        action=PRINT_SETTINGS_UPDATED, actor=actor, store=store, target=store
    )
    return full_config