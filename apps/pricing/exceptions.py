from rest_framework import status
from rest_framework.exceptions import APIException


class PricingValidationError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "اطلاعات قیمت‌گذاری معتبر نیست."
    default_code = "pricing_validation_error"


class ExchangeRateNotFoundError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "برای این ارز نرخی ثبت نشده است."
    default_code = "exchange_rate_not_found"


class CurrencyInactiveError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این ارز غیرفعال است."
    default_code = "currency_inactive"

class CurrencyAlreadyExistsError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "ارزی با این کد قبلاً ثبت شده است."
    default_code = "currency_code_exists"


class ExchangeRateConflictError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "برای این ارز در همین زمان قبلاً نرخی ثبت شده است."
    default_code = "exchange_rate_time_conflict"


class RateChangeTooLargeError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "تغییر نرخ بیش از حد مجاز است."
    default_code = "rate_change_too_large"