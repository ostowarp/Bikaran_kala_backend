"""
خطاهای دامنه‌ی access (نسخه‌ی جدید).
در تیکه ۹ جایگزین exceptions.py قدیمی می‌شود.
"""
from rest_framework import status
from rest_framework.exceptions import APIException


class UnknownPermissionError(ValueError):
    """کد مجوز در دفتر کل نیست. اشتباه برنامه‌نویس است، نه کاربر."""


class PrivilegeEscalationError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "privilege_escalation"
    default_detail = "شما نمی‌توانید دسترسی‌ای را بدهید که خودتان ندارید."


class RoleImmutableError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "role_immutable"
    default_detail = "نقش‌های آماده قابل ویرایش یا حذف نیستند."


class RoleInUseError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "role_in_use"
    default_detail = "این نقش به عضوی داده شده و قابل حذف نیست."


class RoleNameTakenError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "role_name_taken"
    default_detail = "این نام برای نقش قبلاً استفاده شده است."


class InvalidRoleError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_role"
    default_detail = "نقش یا مجوزهای انتخاب‌شده معتبر نیستند."


class OwnerCannotBeMemberError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "owner_cannot_be_member"
    default_detail = "صاحب فروشگاه را نمی‌توان به‌عنوان عضو اضافه کرد."


class MemberNotFoundError(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "not_found"
    default_detail = "عضو پیدا نشد."



class MemberAlreadyExistsError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "member_already_exists"
    default_detail = "این کاربر از قبل عضو فعال است."



class CannotChangeOwnMembershipError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "cannot_change_own_membership"
    default_detail = "نمی‌توانید وضعیت یا نقش عضویت خودتان را تغییر دهید."


class MemberNotActiveError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "member_not_active"
    default_detail = "این عضو فعال نیست و نقشش قابل تغییر نیست."