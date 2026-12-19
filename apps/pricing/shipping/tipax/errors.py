from rest_framework import status
from rest_framework.exceptions import APIException


class TipaxError(APIException):
    """Base of all Tipax errors. Never carries a password or token.

    upstream_status and upstream_message are for logs only and are
    not part of the API response.
    """

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "خطا در ارتباط با تیپاکس."
    default_code = "tipax_error"
    upstream_status = None
    upstream_message = ""


class TipaxNotConfiguredError(TipaxError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "تنظیمات تیپاکس کامل نیست."
    default_code = "tipax_not_configured"


class TipaxNetworkError(TipaxError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "ارتباط با تیپاکس برقرار نشد. دوباره تلاش کنید."
    default_code = "tipax_network_error"


class TipaxAuthError(TipaxError):
    default_detail = "ورود به تیپاکس انجام نشد."
    default_code = "tipax_auth_error"


class TipaxRequestRejectedError(TipaxError):
    default_detail = "تیپاکس درخواست را نپذیرفت."
    default_code = "tipax_request_rejected"


class TipaxBadResponseError(TipaxError):
    default_detail = "پاسخ تیپاکس قابل فهم نبود."
    default_code = "tipax_bad_response"


class TipaxCityNotFoundError(TipaxError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "شهر مورد نظر در فهرست تیپاکس پیدا نشد."
    default_code = "tipax_city_not_found"


class TipaxCityAmbiguousError(TipaxError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "نام شهر با بیش از یک شهر تیپاکس مطابقت دارد."
    default_code = "tipax_city_ambiguous"


class TipaxLocationsNotSyncedError(TipaxError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "فهرست شهرهای تیپاکس هنوز دریافت نشده است."
    default_code = "tipax_locations_not_synced"


class TipaxSettingsChangedError(TipaxError):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "تنظیمات تیپاکس حین دریافت تغییر کرد. دوباره تلاش کنید."
    default_code = "tipax_settings_changed"
