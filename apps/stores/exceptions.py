class StoreError(Exception):
    """پایه خطاهای فروشگاه."""


class SellerRequiredError(StoreError):
    """کاربر هنوز به عنوان فروشنده ثبت‌نام نکرده است."""


class StoreSlugAlreadyExistsError(StoreError):
    """این شناسه آدرس قبلاً توسط فروشگاه دیگری گرفته شده است."""

class InvalidStoreTransitionError(Exception):
    """تغییر وضعیت فروشگاه در وضعیت فعلی مجاز نیست."""


class StoreReasonRequiredError(Exception):
    """وارد کردن دلیل برای این تغییر وضعیت فروشگاه الزامی است."""


class SellerNotActiveError(Exception):
    """فروشنده هنوز فعال نیست و نمی‌توان فروشگاه او را فعال کرد."""
