from django.apps import AppConfig
from django.db.models.signals import post_migrate


def sync_on_migrate(sender, **kwargs):
    from .registry.sync import sync_permissions_and_presets

    sync_permissions_and_presets()


class AccessConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.access"
    verbose_name = "کنترل دسترسی"

    def ready(self):
        # بعد از هر migrate، مجوزها و نقش‌های آماده با کد همگام می‌شوند
        post_migrate.connect(sync_on_migrate, sender=self)