"""
همگام‌سازی مجوزها و نقش‌های آماده با دیتابیس.

- مجوز جدید → ساخته می‌شود
- مجوز تغییرکرده (نام/محدوده) → اصلاح می‌شود
- مجوز حذف‌شده از دفتر کل → از دیتابیس حذف می‌شود
- نقش آماده → ساخته و مجوزهایش دقیقاً مطابق دفتر تنظیم می‌شود
- نقش آماده‌ی قدیمی (که دیگر در دفتر نیست) → فقط اگر هیچ عضوی نداشته باشد حذف می‌شود
"""
from django.db import transaction

from .models import Permission, PlatformMembership, Role, StoreMembership
from .registry_catalog import PERMISSIONS_BY_CODE
from .registry_presets import PRESET_ROLES


def _sync_permissions():
    existing = {p.code: p for p in Permission.objects.all()}
    created = updated = 0

    to_create = []
    for code, definition in PERMISSIONS_BY_CODE.items():
        current = existing.get(code)
        if current is None:
            to_create.append(
                Permission(code=code, scope=definition.scope, label=definition.label)
            )
        elif current.scope != definition.scope or current.label != definition.label:
            current.scope = definition.scope
            current.label = definition.label
            current.save(update_fields=["scope", "label"])
            updated += 1

    if to_create:
        Permission.objects.bulk_create(to_create)
        created = len(to_create)

    deleted, _ = Permission.objects.exclude(code__in=PERMISSIONS_BY_CODE.keys()).delete()
    return created, updated, deleted


def _role_is_in_use(role):
    return (
        StoreMembership.objects.filter(role=role).exists()
        or PlatformMembership.objects.filter(role=role).exists()
    )


def _sync_presets():
    created = 0
    kept_names = set()

    for preset in PRESET_ROLES:
        role, was_created = Role.objects.get_or_create(
            scope=preset.scope,
            store=None,
            name=preset.name,
            defaults={"is_system": True},
        )
        if was_created:
            created += 1
        elif not role.is_system:
            role.is_system = True
            role.save(update_fields=["is_system"])

        permissions = list(Permission.objects.filter(code__in=preset.codes))
        if len(permissions) != len(preset.codes):
            raise RuntimeError(
                f"Preset '{preset.name}': some permission codes are missing in DB"
            )
        role.permissions.set(permissions)
        kept_names.add((preset.scope, preset.name))

    removed = 0
    stale = []
    for role in Role.objects.filter(store__isnull=True, is_system=True):
        if (role.scope, role.name) in kept_names:
            continue
        if _role_is_in_use(role):
            stale.append(role.name)
        else:
            role.delete()
            removed += 1

    return created, removed, stale


@transaction.atomic
def sync_permissions_and_presets(**kwargs):
    perm_created, perm_updated, perm_deleted = _sync_permissions()
    preset_created, preset_removed, preset_stale = _sync_presets()
    return {
        "permissions_created": perm_created,
        "permissions_updated": perm_updated,
        "permissions_deleted": perm_deleted,
        "presets_created": preset_created,
        "presets_removed": preset_removed,
        "presets_stale_in_use": preset_stale,
    }