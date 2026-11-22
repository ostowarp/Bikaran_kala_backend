"""
فهرست مجوزهای فروشگاه — بخش دوم (۷ بخش).
علامت S یعنی مجوز حساس (پرخطر).
"""
from .types import STORE, S, build_module

STORE_MODULES_B = (
    build_module(
        STORE,
        "customers",
        "مشتریان",
        (
            ("customer.view", "مشاهده مشتریان"),
            ("customer.create", "ایجاد مشتری"),
            ("customer.update", "ویرایش مشتری"),
            ("customer.delete", "حذف مشتری", S),
            ("customer.import", "ورود گروهی مشتریان", S),
            ("customer.export", "خروجی مشتریان"),
            ("customer.ledger.view", "مشاهده حساب مشتری"),
            ("customer.credit.manage", "تعیین سقف اعتبار مشتری", S),
        ),
    ),
    build_module(
        STORE,
        "orders",
        "سفارش‌ها",
        (
            ("order.view", "مشاهده سفارش‌ها"),
            ("order.update", "ویرایش سفارش"),
            ("order.confirm", "تأیید سفارش"),
            ("order.prepare", "آماده‌سازی سفارش"),
            ("order.ship", "ارسال سفارش"),
            ("order.complete", "تکمیل سفارش"),
            ("order.cancel", "لغو سفارش", S),
            ("order.refund", "بازپرداخت سفارش", S),
            ("order.export", "خروجی سفارش‌ها"),
            ("return.view", "مشاهده درخواست‌های مرجوعی"),
            ("return.approve", "تأیید مرجوعی", S),
        ),
    ),
    build_module(
        STORE,
        "accounting",
        "حسابداری",
        (
            ("account.view", "مشاهده سرفصل‌های حسابداری"),
            ("account.manage", "مدیریت سرفصل‌های حسابداری", S),
            ("journal.view", "مشاهده اسناد حسابداری"),
            ("journal.create", "ثبت سند حسابداری"),
            ("journal.reverse", "برگشت سند حسابداری", S),
            ("period.view", "مشاهده دوره‌های مالی"),
            ("period.close", "بستن دوره مالی", S),
            ("payment.view", "مشاهده دریافت و پرداخت‌ها"),
            ("payment.create", "ثبت دریافت و پرداخت"),
            ("payment.cancel", "ابطال دریافت و پرداخت", S),
            ("expense.view", "مشاهده هزینه‌ها"),
            ("expense.create", "ثبت هزینه"),
            ("expense.delete", "حذف هزینه", S),
            ("cheque.view", "مشاهده چک‌ها"),
            ("cheque.manage", "مدیریت چک‌ها"),
        ),
    ),
    build_module(
        STORE,
        "settlements",
        "تسویه و برداشت",
        (
            ("settlement.view", "مشاهده تسویه‌ها"),
            ("payout.view", "مشاهده برداشت‌ها"),
            ("payout.request", "درخواست برداشت", S),
            ("bank_account.view", "مشاهده حساب‌های بانکی"),
            ("bank_account.manage", "مدیریت حساب‌های بانکی", S),
        ),
    ),
    build_module(
        STORE,
        "marketing",
        "بازاریابی",
        (
            ("discount.view", "مشاهده تخفیف‌ها"),
            ("discount.manage", "مدیریت تخفیف‌ها"),
            ("coupon.view", "مشاهده کدهای تخفیف"),
            ("coupon.manage", "مدیریت کدهای تخفیف"),
            ("campaign.view", "مشاهده کمپین‌ها"),
            ("campaign.manage", "مدیریت کمپین‌ها"),
        ),
    ),
    build_module(
        STORE,
        "reports",
        "گزارش‌ها",
        (
            ("sales.view", "گزارش فروش"),
            ("purchases.view", "گزارش خرید"),
            ("inventory.view", "گزارش انبار"),
            ("customers.view", "گزارش مشتریان"),
            ("financial.view", "گزارش‌های مالی", S),
            ("profit.view", "گزارش سود و زیان", S),
        ),
    ),
    build_module(
        STORE,
        "audit",
        "گزارش فعالیت‌ها",
        (
            ("log.view", "مشاهده گزارش فعالیت‌ها", S),
            ("log.export", "خروجی گزارش فعالیت‌ها", S),
        ),
    ),
    build_module(
        STORE,
        "pricing",
        "قیمت‌گذاری و مالیات",
        (
            ("tax_class.view", "مشاهده طبقه‌های مالیاتی"),
            ("tax_class.manage", "مدیریت طبقه‌های مالیاتی", S),
            ("tax_rate.view", "مشاهده نرخ‌های مالیات"),
            ("tax_rate.manage", "ثبت نرخ مالیات", S),
            ("settings.view", "مشاهده تنظیمات قیمت‌گذاری"),
            ("settings.update", "ویرایش تنظیمات قیمت‌گذاری", S),
        ),
    ),
)