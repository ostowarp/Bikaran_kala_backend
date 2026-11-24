from rest_framework import status
from rest_framework.exceptions import APIException


class CatalogValidationError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "اطلاعات واردشده معتبر نیست."
    default_code = "catalog_validation_error"


class CodeAlreadyExistsError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این کد قبلاً استفاده شده است."
    default_code = "code_already_exists"


class DuplicateOptionError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این گزینه (عنوان یا مقدار) قبلاً برای این ویژگی ثبت شده است."
    default_code = "option_already_exists"


class ImmutableFieldError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این فیلد بعد از ساخت قابل تغییر نیست."
    default_code = "immutable_field"


class CatalogItemNotFoundError(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "مورد درخواستی پیدا نشد."
    default_code = "catalog_item_not_found"


class ProductNotEditableError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "این کالا در وضعیت فعلی قابل ویرایش نیست."
    default_code = "product_not_editable"


class BarcodeAlreadyUsedError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این بارکد قبلاً برای کالای دیگری ثبت شده است."
    default_code = "barcode_already_used"


class BarcodeBelongsToOtherProductError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "این بارکد متعلق به کالای دیگری است."
    default_code = "barcode_belongs_to_other_product"