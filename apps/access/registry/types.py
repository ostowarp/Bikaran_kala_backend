"""
قالب تعریف مجوزها (Permission definitions).

کد هر مجوز:
  فروشگاه:  module.resource.action           مثل  pos.sale.void
  پلتفرم:   platform.module.resource.action  مثل  platform.sellers.seller.approve
"""
import re
from dataclasses import dataclass

# این دو مقدار باید با Scope در models.py یکی باشند.
STORE = "store"
PLATFORM = "platform"

# علامت «حساس». برای مجوزهای پرخطر مثل حذف، برگشت سند و تسویه استفاده می‌شود.
S = True

CODE_RE = re.compile(r"^[a-z_]+(\.[a-z_]+){2,3}$")


@dataclass(frozen=True)
class PermissionDef:
    code: str
    label: str
    scope: str
    module: str
    sensitive: bool = False


@dataclass(frozen=True)
class ModuleDef:
    code: str
    label: str
    scope: str
    permissions: tuple


def build_module(scope, code, label, items):
    """
    items: لیستی از (suffix, label) یا (suffix, label, S)
    مثال: ("sale.void", "ابطال فروش", S)
    """
    if scope not in (STORE, PLATFORM):
        raise ValueError(f"Unknown scope: {scope}")

    prefix = f"platform.{code}" if scope == PLATFORM else code
    permissions = []
    seen = set()

    for item in items:
        suffix, perm_label, *rest = item
        sensitive = bool(rest[0]) if rest else False
        full_code = f"{prefix}.{suffix}"

        if not CODE_RE.match(full_code):
            raise ValueError(f"Invalid permission code: {full_code}")
        if full_code in seen:
            raise ValueError(f"Duplicate permission code: {full_code}")
        seen.add(full_code)

        permissions.append(
            PermissionDef(
                code=full_code,
                label=perm_label,
                scope=scope,
                module=code,
                sensitive=sensitive,
            )
        )

    return ModuleDef(
        code=code,
        label=label,
        scope=scope,
        permissions=tuple(permissions),
    )