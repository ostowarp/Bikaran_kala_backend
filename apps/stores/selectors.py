from .models import Store


def get_stores_for_user(user):
    """فقط فروشگاه‌هایی را برمی‌گرداند که متعلق به این کاربر باشند."""
    if not hasattr(user, "seller"):
        return Store.objects.none()
    return Store.objects.filter(seller=user.seller)


def get_store_by_id_for_user(*, user, store_id):
    """
    دریافت یک فروشگاه با آیدی.
    اگر فروشگاه متعلق به این کاربر نباشد (حمله IDOR)، خروجی None است!
    """
    if not hasattr(user, "seller"):
        return None
    return Store.objects.filter(seller=user.seller, pk=store_id).first()