from itertools import count
from rest_framework.test import APIClient

from apps.access.factories import add_platform_member, make_user

from apps.catalog.models import (
    Attribute,
    AttributeOption,
    Barcode,
    Brand,
    CatalogProduct,
    Category,
    ProductVariant,
    Unit,
)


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


_seq = count(1)


def make_unit(code=None, **kwargs):
    n = next(_seq)
    kwargs.setdefault("name", f"واحد {n}")
    return Unit.objects.create(code=code or f"unit-{n}", **kwargs)


def make_category(name=None, slug=None, parent=None, **kwargs):
    n = next(_seq)
    return Category.objects.create(
        name=name or f"دسته {n}",
        slug=slug or f"cat-{n}",
        parent=parent,
        **kwargs,
    )


def make_brand(name=None, **kwargs):
    n = next(_seq)
    kwargs.setdefault("slug", f"brand-{n}")
    return Brand.objects.create(name=name or f"برند {n}", **kwargs)


def make_attribute(value_type=Attribute.ValueType.SELECT, code=None, **kwargs):
    n = next(_seq)
    kwargs.setdefault("name", f"ویژگی {n}")
    return Attribute.objects.create(
        code=code or f"attr-{n}", value_type=value_type, **kwargs
    )


def make_option(attribute, label=None, value=None, **kwargs):
    n = next(_seq)
    return AttributeOption.objects.create(
        attribute=attribute,
        label=label or f"گزینه {n}",
        value=value or f"opt-{n}",
        **kwargs,
    )


def make_product(created_by=None, store=None, name=None, **kwargs):
    """کالای خام (بدون واریانت). created_by خالی باشد کاربر تازه ساخته می‌شود."""
    n = next(_seq)
    if created_by is None:
        created_by = make_user()
    return CatalogProduct.objects.create(
        name=name or f"کالا {n}",
        created_by=created_by,
        created_by_store=store,
        **kwargs,
    )


def make_variant(product, name="", **kwargs):
    return ProductVariant.objects.create(product=product, name=name, **kwargs)


def make_barcode(product, code=None, created_by=None):
    """بارکد ۱۳ رقمی یکتا. اتصال به واریانت جدا انجام می‌شود."""
    n = next(_seq)
    return Barcode.objects.create(
        product=product,
        code=code or f"62600{n:08d}",
        created_by=created_by or product.created_by,
    )