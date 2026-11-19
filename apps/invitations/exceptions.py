"""خطاهای اپ دعوت‌نامه.

همه APIException هستند تا هندلر خطای پروژه آن‌ها را به قالب
{"error": {"code", "message", "details"}} تبدیل کند.

خطاهای مشترک (نقش نامعتبر، صاحب فروشگاه، عضو تکراری) اینجا
دوباره تعریف نمی‌شوند؛ از apps.access.exceptions استفاده می‌کنیم.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidPhoneError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_phone"
    default_detail = "شمارهٔ موبایل معتبر نیست."


class InvitationNotFoundError(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "invitation_not_found"
    default_detail = "دعوت‌نامه پیدا نشد."


class InvitationNotPendingError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invitation_not_pending"
    default_detail = "این دعوت‌نامه دیگر قابل استفاده نیست."


class InvitationExpiredError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invitation_expired"
    default_detail = "مدت اعتبار این دعوت‌نامه تمام شده است."


class InvitationPhoneMismatchError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "invitation_phone_mismatch"
    default_detail = "این دعوت‌نامه برای شمارهٔ دیگری صادر شده است."

class AccountAlreadyExistsError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "account_already_exists"
    default_detail = (
        "با این شماره قبلاً حساب ساخته شده است. "
        "وارد حساب خود شوید و دوباره لینک دعوت را باز کنید."
    )


class InvalidNameError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_name"
    default_detail = "نام و نام خانوادگی معتبر نیست."


class InvalidPasswordError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_password"
    default_detail = "رمز عبور معتبر نیست."