"""
دروازه‌ی سرویس‌های access.

منطق اصلی در این فایل‌هاست:
  checks.py          نگهبان دسترسی
  role/services.py   ساخت، ویرایش و حذف نقش
  member/services.py اعضای فروشگاه و کارکنان پلتفرم

بقیه‌ی برنامه (views، permissions و...) از همین‌جا import می‌کنند.
"""
from .checks import (
    get_active_platform_membership,
    get_active_store_membership,
    get_user_platform_permission_codes,
    get_user_store_permission_codes,
    has_platform_permission,
    has_store_access,
    has_store_permission,
    is_store_owner,
)
from .members.services import (
    add_store_member,
    deactivate_platform_member,
    deactivate_store_member,
    set_platform_role,
)
from .roles.services import (
    assert_can_grant,
    create_store_role,
    delete_store_role,
    update_store_role,
)

__all__ = [
    "add_store_member",
    "assert_can_grant",
    "create_store_role",
    "deactivate_platform_member",
    "deactivate_store_member",
    "delete_store_role",
    "get_active_platform_membership",
    "get_active_store_membership",
    "get_user_platform_permission_codes",
    "get_user_store_permission_codes",
    "has_platform_permission",
    "has_store_access",
    "has_store_permission",
    "is_store_owner",
    "set_platform_role",
    "update_store_role",
]