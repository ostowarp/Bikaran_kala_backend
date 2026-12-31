"""
نقش‌های آماده (Preset roles): ۹ نقش فروشگاه + ۷ نقش پلتفرم.

الگوها:
  @all        همه‌ی مجوزهای محدوده
  @view       همه‌ی مجوزهای مشاهده
  @sensitive  همه‌ی مجوزهای حساس
  module.*    همه‌ی مجوزهای یک بخش (در پلتفرم: platform.module.*)
  code        یک مجوز مشخص
"""
from dataclasses import dataclass

from .catalog import ALL_PERMISSIONS, expand_with_required
from .types import PLATFORM, STORE


@dataclass(frozen=True)
class PresetRole:
    name: str
    scope: str
    description: str
    codes: frozenset


def _match(scope, pattern):
    """کدهای مطابق با یک الگو. اگر چیزی پیدا نشود، خطا می‌دهد."""
    pool = [p for p in ALL_PERMISSIONS if p.scope == scope]

    if pattern == "@all":
        found = {p.code for p in pool}
    elif pattern == "@view":
        found = {p.code for p in pool if p.code.endswith(".view")}
    elif pattern == "@sensitive":
        found = {p.code for p in pool if p.sensitive}
    elif pattern.endswith(".*"):
        module = pattern[:-2]
        if scope == PLATFORM:
            if not module.startswith("platform."):
                raise ValueError(f"Platform pattern must start with 'platform.': {pattern}")
            module = module[len("platform."):]
        found = {p.code for p in pool if p.module == module}
    else:
        found = {p.code for p in pool if p.code == pattern}

    if not found:
        raise ValueError(f"Preset pattern matches nothing: {pattern} ({scope})")
    return found


def _role(scope, name, description, grants, excludes=()):
    codes = set()
    for pattern in grants:
        codes |= _match(scope, pattern)

    removed = set()
    for pattern in excludes:
        removed |= _match(scope, pattern)

    codes -= removed
    codes = expand_with_required(codes)  # وابستگی‌های خودکار
    return PresetRole(
        name=name,
        scope=scope,
        description=description,
        codes=frozenset(codes),
    )


STORE_PRESETS = (
    _role(
        STORE,
        "مدیر فروشگاه",
        "دسترسی کامل به‌جز مدیریت نقش‌ها، تنظیمات حساس، برداشت، بستن دوره مالی و گزارش فعالیت‌ها.",
        ["@all"],
        [
            "members.role.manage",
            "store.settings.update",
            "pricing.settings.update",
            "settlements.payout.request",
            "accounting.period.close",
            "audit.*",
        ],
    ),
    _role(
        STORE,
        "ناظر فروشگاه",
        "فقط مشاهده‌ی بخش‌ها، بدون گزارش‌های مالی و گزارش فعالیت‌ها.",
        ["@view"],
        ["@sensitive"],
    ),
    _role(
        STORE,
        "صندوق‌دار",
        "باز و بستن صندوق و ثبت فروش. بدون ابطال و تخفیف.",
        [
            "pos.session.view",
            "pos.session.open",
            "pos.session.close",
            "pos.sale.create",
            "pos.cash.view",
            "products.product.view",
            "customers.customer.view",
            "sales.invoice.view",
            "sales.invoice.print",
        ],
    ),
    _role(
        STORE,
        "انباردار",
        "موجودی، گردش انبار، انتقال و انبارگردانی. بدون مدیریت انبارها و تأیید انتقال.",
        [
            "inventory.*",
            "products.product.view",
            "reports.inventory.view",
            "purchases.purchase.view",
            "purchases.purchase.receive",
        ],
        ["inventory.transfer.approve", "inventory.warehouse.manage"],
    ),
    _role(
        STORE,
        "حسابدار",
        "حسابداری و گزارش‌های مالی. بدون بستن دوره مالی.",
        [
            "accounting.*",
            "sales.sale.view",
            "sales.invoice.view",
            "purchases.purchase.view",
            "suppliers.supplier.view",
            "suppliers.supplier.ledger.view",
            "customers.customer.view",
            "customers.customer.ledger.view",
            "reports.sales.view",
            "reports.purchases.view",
            "reports.financial.view",
            "reports.profit.view",
            "settlements.settlement.view",
            "settlements.payout.view",
            "settlements.bank_account.view",
            "pricing.tax_class.manage",
            "pricing.tax_rate.manage",
            "pricing.settings.view",
        ],
        ["accounting.period.close"],
    ),
    _role(
        STORE,
        "مسئول سفارش‌ها",
        "مدیریت سفارش‌های آنلاین. بدون بازپرداخت.",
        [
            "orders.*",
            "products.product.view",
            "customers.customer.view",
            "inventory.stock.view",
        ],
        ["orders.order.refund"],
    ),
    _role(
        STORE,
        "مسئول محصولات",
        "مدیریت محصولات، دسته‌بندی و برند. بدون حذف محصول.",
        [
            "products.*",
            "inventory.stock.view",
            "marketing.discount.view",
            "marketing.coupon.view",
            "marketing.coupon.manage",
            "pricing.tax_class.view",
        ],
        ["products.product.delete"],
    ),
    _role(
        STORE,
        "مسئول خرید",
        "ثبت خرید و مدیریت تأمین‌کنندگان. بدون حذف، لغو و تأیید برگشت خرید.",
        [
            "purchases.*",
            "suppliers.*",
            "products.product.view",
            "inventory.stock.view",
        ],
        [
            "purchases.purchase.delete",
            "purchases.purchase.cancel",
            "purchases.purchase_return.approve",
            "suppliers.supplier.delete",
        ],
    ),
    _role(
        STORE,
        "مسئول فروش",
        "ثبت و پیگیری فروش و مشتریان. بدون حذف، ابطال، تخفیف و برگشت فروش.",
        [
            "sales.*",
            "customers.customer.view",
            "customers.customer.create",
            "customers.customer.update",
            "customers.customer.ledger.view",
            "products.product.view",
            "reports.sales.view",
        ],
        [
            "sales.sale.delete",
            "sales.sale.void",
            "sales.sale.discount.apply",
            "sales.sale.return.create",
        ],
    ),
)


PLATFORM_PRESETS = (
    _role(
        PLATFORM,
        "مدیر پلتفرم",
        "دسترسی کامل به همه‌ی بخش‌های پلتفرم.",
        ["@all"],
    ),
    _role(
        PLATFORM,
        "کارشناس تأیید فروشندگان",
        "بررسی مدارک و تأیید یا رد فروشندگان و فروشگاه‌ها.",
        ["platform.sellers.*", "platform.users.user.view"],
        [
            "platform.sellers.seller.activate_direct",
            "platform.sellers.seller.suspend",
            "platform.sellers.store.suspend",
            "platform.sellers.store_data.view",
        ],
    ),
    _role(
        PLATFORM,
        "حسابدار مرکزی",
        "حسابداری مرکزی و مشاهده‌ی تسویه‌ها و کمیسیون‌ها. بدون بستن دوره مالی.",
        [
            "platform.accounting.*",
            "platform.settlements.settlement.view",
            "platform.settlements.commission.view",
            "platform.settlements.payout.view",
            "platform.reports.financial.view",
            "platform.reports.sales.view",
            "platform.orders.order.view",
        ],
        ["platform.accounting.period.close"],
    ),
    _role(
        PLATFORM,
        "انباردار مرکزی",
        "مشاهده و اصلاح موجودی مرکزی.",
        [
            "platform.inventory.*",
            "platform.orders.order.view",
            "platform.catalog.product.view",
        ],
    ),
    _role(
        PLATFORM,
        "مسئول سفارش‌ها",
        "پیگیری سفارش‌ها و اختلاف‌ها. بدون بازپرداخت.",
        [
            "platform.orders.*",
            "platform.users.customer.view",
            "platform.support.ticket.view",
        ],
        ["platform.orders.order.refund"],
    ),
    _role(
        PLATFORM,
        "پشتیبان",
        "پاسخ به تیکت‌ها و مشاهده‌ی اطلاعات لازم برای پشتیبانی.",
        [
            "platform.support.*",
            "platform.orders.order.view",
            "platform.orders.dispute.view",
            "platform.users.user.view",
            "platform.users.customer.view",
            "platform.sellers.seller.view",
            "platform.sellers.store.view",
        ],
    ),
    _role(
        PLATFORM,
        "مدیر محتوا و کاتالوگ",
        "مدیریت دسته‌بندی، برند، محصولات و بازاریابی.",
        ["platform.catalog.*", "platform.marketing.*"],
        ["platform.marketing.discount.manage"],
    ),
)

PRESET_ROLES = STORE_PRESETS + PLATFORM_PRESETS

_names = [(r.scope, r.name) for r in PRESET_ROLES]
if len(_names) != len(set(_names)):
    raise ValueError("Duplicate preset role names")