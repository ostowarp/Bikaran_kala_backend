"""
دفتر کل مجوزها (Permission catalog) + وابستگی خودکار.

- ALL_PERMISSIONS: همه‌ی ۱۸۶ مجوز
- expand_with_required(codes): مجوزهای لازم را خودکار به مجموعه اضافه می‌کند
"""
from .platform import PLATFORM_MODULES
from .store_a import STORE_MODULES_A
from .store_b import STORE_MODULES_B
from .types import PLATFORM, STORE

ALL_MODULES = tuple(STORE_MODULES_A) + tuple(STORE_MODULES_B) + tuple(PLATFORM_MODULES)

ALL_PERMISSIONS = tuple(p for m in ALL_MODULES for p in m.permissions)
PERMISSIONS_BY_CODE = {p.code: p for p in ALL_PERMISSIONS}

if len(PERMISSIONS_BY_CODE) != len(ALL_PERMISSIONS):
    raise ValueError("Duplicate permission codes in catalog")

STORE_CODES = frozenset(p.code for p in ALL_PERMISSIONS if p.scope == STORE)
PLATFORM_CODES = frozenset(p.code for p in ALL_PERMISSIONS if p.scope == PLATFORM)
SENSITIVE_CODES = frozenset(p.code for p in ALL_PERMISSIONS if p.sensitive)


# قانون ۲: وابستگی‌های خاص (جایی که قانون خودکار «مشاهده» جواب نمی‌دهد)
EXTRA_REQUIRES = {
    # محصولات
    "products.product.price.update": ("products.product.view",),
    # فروش
    "sales.sale.create": ("products.product.view", "customers.customer.view"),
    "sales.sale.discount.apply": ("sales.sale.view",),
    "sales.sale.return.create": ("sales.sale.view",),
    # صندوق
    "pos.sale.create": ("pos.session.view", "products.product.view"),
    "pos.sale.void": ("pos.session.view", "products.product.view"),
    "pos.sale.discount.apply": ("pos.session.view", "products.product.view"),
    # خرید
    "purchases.purchase.create": ("suppliers.supplier.view", "products.product.view"),
    # تأمین‌کنندگان و مشتریان
    "suppliers.supplier.ledger.view": ("suppliers.supplier.view",),
    "customers.customer.ledger.view": ("customers.customer.view",),
    "customers.customer.credit.manage": ("customers.customer.view",),
    # بازاریابی
    "marketing.coupon.manage": ("marketing.coupon.view",),
    "marketing.discount.manage": ("marketing.discount.view",),
    # پلتفرم
    "platform.sellers.store_data.view": (
        "platform.sellers.seller.view",
        "platform.sellers.store.view",
    ),
    "platform.settings.gateway.manage": ("platform.settings.setting.view",),
    "platform.settings.shipping.manage": ("platform.settings.setting.view",),
    "platform.marketing.discount.manage": (
        "platform.marketing.discount.view",
    ),
    "platform.marketing.coupon.manage": (
        "platform.marketing.coupon.view",
    ),
}


def _validate_extra_requires():
    for code, required in EXTRA_REQUIRES.items():
        if code not in PERMISSIONS_BY_CODE:
            raise ValueError(f"EXTRA_REQUIRES: unknown code {code}")
        for req in required:
            if req not in PERMISSIONS_BY_CODE:
                raise ValueError(f"EXTRA_REQUIRES: unknown required code {req}")
            if PERMISSIONS_BY_CODE[req].scope != PERMISSIONS_BY_CODE[code].scope:
                raise ValueError(f"EXTRA_REQUIRES: scope mismatch {code} -> {req}")


_validate_extra_requires()


def required_for(code):
    """مجوزهای لازمِ مستقیمِ یک کد (بدون خودِ کد)."""
    required = set(EXTRA_REQUIRES.get(code, ()))

    resource, _, action = code.rpartition(".")
    if action != "view":
        view_code = f"{resource}.view"
        if view_code in PERMISSIONS_BY_CODE:
            required.add(view_code)

    return required


def expand_with_required(codes):
    """
    مجموعه‌ای از کدها را می‌گیرد و همه‌ی وابستگی‌ها را (به‌صورت زنجیره‌ای)
    اضافه می‌کند. کدِ ناشناخته را دست نمی‌زند (اعتبارسنجی جای دیگری است).
    """
    result = set(codes)
    pending = list(result)

    while pending:
        code = pending.pop()
        if code not in PERMISSIONS_BY_CODE:
            continue
        for req in required_for(code):
            if req not in result:
                result.add(req)
                pending.append(req)

    return result