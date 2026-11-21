"""
Selectorهای access: فقط خواندن، بدون تغییر دادن داده.
"""


from .registry.catalog import ALL_MODULES
from .registry.types import PLATFORM, STORE






def get_permission_catalog(scope):
    """
    فهرست بخش‌بندی‌شده‌ی مجوزها از دفتر کل.
    scope: "store" یا "platform"
    خروجی: لیستی از بخش‌ها، هر بخش شامل code، label و permissions.
    """
    if scope not in (STORE, PLATFORM):
        raise ValueError(f"Unknown scope: {scope}")

    return [
        {
            "code": module.code,
            "label": module.label,
            "permissions": [
                {
                    "code": p.code,
                    "label": p.label,
                    "sensitive": p.sensitive,
                }
                for p in module.permissions
            ],
        }
        for module in ALL_MODULES
        if module.scope == scope
    ]