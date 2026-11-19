import logging
from typing import Any

from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.views import set_rollback
from rest_framework_simplejwt.exceptions import InvalidToken

logger = logging.getLogger(__name__)

# پیام فارسی پیش‌فرض بر اساس کد وضعیت HTTP
DEFAULT_MESSAGES: dict[int, str] = {
    400: "درخواست نامعتبر است.",
    401: "برای ادامه باید وارد حساب کاربری شوید.",
    403: "شما اجازه انجام این کار را ندارید.",
    404: "مورد درخواستی پیدا نشد.",
    405: "این روش درخواست (HTTP Method) برای این آدرس مجاز نیست.",
    415: "نوع داده ارسالی پشتیبانی نمی‌شود.",
    429: "تعداد درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید.",
    500: "خطای داخلی سرور. لطفاً بعداً دوباره تلاش کنید.",
}

# کد ثابت قابل استفاده برای فرانت‌اند
ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    415: "unsupported_media_type",
    429: "throttled",
    500: "server_error",
}

VALIDATION_MESSAGE = "اطلاعات واردشده معتبر نیست."
TOKEN_INVALID_MESSAGE = "نشست شما منقضی شده یا نامعتبر است. دوباره وارد شوید."


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def _custom_message(exc: Exception) -> str | None:
    """اگر برنامه‌نویس پیام اختصاصی داده، همان را برمی‌گرداند."""
    if isinstance(exc, exceptions.Throttled):
        return None  # پیام انگلیسی DRF شامل ثانیه است؛ از پیام خودمان استفاده می‌کنیم
    if isinstance(exc, exceptions.APIException):
        if str(exc.detail) != str(exc.default_detail):
            return str(exc.detail)
    return None


def _is_project_error(exc: Exception) -> bool:
    """خطاهایی که خودمان در اپ‌های پروژه (apps.*) تعریف کرده‌ایم."""
    return isinstance(exc, exceptions.APIException) and type(
        exc
    ).__module__.startswith("apps.")

def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = drf_exception_handler(exc, context)

    # خطای پیش‌بینی‌نشده (باگ). جزئیات فقط در لاگ سرور ثبت می‌شود، نه در پاسخ
    if response is None:
        logger.error("Unhandled exception in API view", exc_info=exc)
        set_rollback()
        return Response(
            _error_payload("server_error", DEFAULT_MESSAGES[500]), status=500
        )

    status_code = response.status_code

    if isinstance(exc, exceptions.ValidationError):
        data = response.data
        field_errors = data if isinstance(data, dict) else {"non_field_errors": data}
        payload = _error_payload("validation_error", VALIDATION_MESSAGE, field_errors)
    elif isinstance(exc, InvalidToken):
        # جزئیات داخلی توکن (که انگلیسی و فنی است) به کاربر نشان داده نمی‌شود
        payload = _error_payload("token_not_valid", TOKEN_INVALID_MESSAGE)


    elif _is_project_error(exc):
        # خطای خودمان: کد و پیام فارسی همان کلاس به فرانت می‌رسد
        code = exc.get_codes()
        if not isinstance(code, str):
            code = exc.default_code
        payload = _error_payload(code, str(exc.detail))


    else:
        extra: dict[str, Any] = {}
        if isinstance(exc, exceptions.Throttled):
            extra["retry_after_seconds"] = exc.wait
        payload = _error_payload(
            ERROR_CODES.get(status_code, "error"),
            _custom_message(exc)
            or DEFAULT_MESSAGES.get(status_code, "خطایی رخ داده است."),
            extra,
        )

    # همان آبجکت response را نگه می‌داریم تا هدرها (مثل Retry-After) حفظ شوند
    response.data = payload
    return response

