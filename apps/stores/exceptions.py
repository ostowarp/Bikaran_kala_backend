class StoreError(Exception):
    """پایه خطاهای فروشگاه."""


class SellerRequiredError(StoreError):
    """کاربر هنوز به عنوان فروشنده ثبت‌نام نکرده است."""


class StoreSlugAlreadyExistsError(StoreError):
    """این شناسه آدرس قبلاً توسط فروشگاه دیگری گرفته شده است."""