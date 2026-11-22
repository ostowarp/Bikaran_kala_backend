"""
ابزارهای ساخت داده‌ی آزمایشی (فقط برای تست‌ها).
"""
from itertools import count

from django.contrib.auth import get_user_model

from apps.sellers.models import Seller
from apps.stores.models import Store

from .models import Permission, PlatformMembership, Role, StoreMembership
from .registry.catalog import expand_with_required
from .registry.types import PLATFORM, STORE

PASSWORD = "Str0ng-pass-123"
_counter = count(1)


def make_user():
    n = next(_counter)
    return get_user_model().objects.create_user(
        phone_number=f"0912{n:07d}", password=PASSWORD
    )


def make_store():
    """برمی‌گرداند: (صاحب فروشگاه، فروشگاه)"""
    owner = make_user()
    n = next(_counter)
    seller = Seller.objects.create(
        owner=owner,
        seller_type="personal",
        name=f"فروشنده {n}",
        phone_number=owner.phone_number,
    )
    store = Store.objects.create(
        seller=seller,
        name=f"فروشگاه {n}",
        slug=f"store-{n}",
        phone_number=owner.phone_number,
        address="تهران",
    )
    return owner, store


def make_store_role(store, codes):
    n = next(_counter)
    role = Role.objects.create(
        scope=STORE, store=store, name=f"نقش آزمایشی {n}", is_system=False
    )
    role.permissions.set(
        Permission.objects.filter(code__in=expand_with_required(codes))
    )
    return role


def add_member(store, codes):
    """کاربر تازه با نقشی از همین مجوزها عضو فروشگاه می‌شود. برمی‌گرداند: (کاربر، عضویت)"""
    user = make_user()
    role = make_store_role(store, codes)
    membership = StoreMembership.objects.create(
        store=store, user=user, role=role, is_active=True
    )
    return user, membership


def add_platform_member(codes):
    """کاربر تازه با نقش پلتفرمی ساخته می‌شود. برمی‌گرداند: (کاربر، عضویت)"""
    user = make_user()
    n = next(_counter)
    role = Role.objects.create(
        scope=PLATFORM, store=None, name=f"نقش پلتفرم آزمایشی {n}", is_system=False
    )
    role.permissions.set(
        Permission.objects.filter(code__in=expand_with_required(codes))
    )
    membership = PlatformMembership.objects.create(
        user=user, role=role, is_active=True
    )
    return user, membership