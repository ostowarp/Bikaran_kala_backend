from rest_framework.test import APIClient

from apps.access.factories import add_platform_member


def make_staff(codes):
    """کاربر پلتفرمی با نقشی که فقط همین مجوزها را دارد."""
    user, _membership = add_platform_member(list(codes))
    return user


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def items(response):
    """فهرست نتایج پاسخ صفحه‌بندی‌شده (یا خود لیست)."""
    data = response.data
    if isinstance(data, list):
        return data
    for key in ("results", "items", "data"):
        if key in data:
            return data[key]
    raise AssertionError(f"کلید فهرست در پاسخ پیدا نشد: {list(data.keys())}")