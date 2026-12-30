"""
فهرست مجوزهای پلتفرم (۱۲ بخش، مخصوص تیم خود پلتفرم).
کد نهایی هر مجوز با platform. شروع می‌شود.
علامت S یعنی مجوز حساس (پرخطر).
"""
from .types import PLATFORM, S, build_module

PLATFORM_MODULES = (
    build_module(
        PLATFORM,
        "sellers",
        "فروشندگان",
        (
            ("seller.view", "مشاهده فروشندگان"),
            ("seller.approve", "تأیید فروشنده", S),
            ("seller.reject", "رد فروشنده", S),
            ("seller.activate_direct", "فعال‌سازی مستقیم فروشنده", S),
            ("seller.suspend", "تعلیق فروشنده", S),
            ("document.view", "مشاهده مدارک فروشندگان"),
            ("store.view", "مشاهده فروشگاه‌ها"),
            ("store.approve", "تأیید فروشگاه", S),
            ("store.suspend", "تعلیق فروشگاه", S),
            ("store_data.view", "مشاهده اطلاعات داخلی فروشگاه (فقط‌خواندنی)", S),
        ),
    ),
    build_module(
        PLATFORM,
        "users",
        "کاربران",
        (
            ("user.view", "مشاهده کاربران"),
            ("user.update", "ویرایش کاربر"),
            ("user.deactivate", "غیرفعال کردن کاربر", S),
            ("user.reset_password", "بازنشانی رمز عبور کاربر", S),
            ("customer.view", "مشاهده مشتریان بازار"),
        ),
    ),
    build_module(
        PLATFORM,
        "staff",
        "کارکنان پلتفرم",
        (
            ("member.view", "مشاهده کارکنان"),
            ("member.invite", "دعوت کارمند جدید"),
            ("member.deactivate", "غیرفعال کردن کارمند", S),
            ("role.view", "مشاهده نقش‌ها"),
            ("role.manage", "ایجاد و ویرایش نقش‌ها", S),
            ("log.view", "مشاهده گزارش فعالیت‌ها", S),
        ),
    ),
    build_module(
        PLATFORM,
        "catalog",
        "کاتالوگ",
        (
            ("category.view", "مشاهده دسته‌بندی‌ها"),
            ("category.manage", "مدیریت دسته‌بندی‌ها"),
            ("unit.view", "مشاهده واحدهای اندازه‌گیری"),
            ("unit.manage", "مدیریت واحدهای اندازه‌گیری"),
            ("attribute.view", "مشاهده ویژگی‌ها و گزینه‌ها"),
            ("attribute.manage", "مدیریت ویژگی‌ها و گزینه‌ها"),
            ("brand.view", "مشاهده برندها"),
            ("brand.manage", "مدیریت برندها"),
            ("brand_request.view", "مشاهده درخواست‌های برند"),
            ("brand_request.review", "تأیید یا رد درخواست برند", S),
            ("product.view", "مشاهده محصولات فروشندگان"),
            ("product.create", "ایجاد محصول کاتالوگ"),
            ("product.update", "ویرایش محصول کاتالوگ"),
            ("product.moderate", "بررسی و تأیید محصولات", S),
        ),
    ),
    build_module(
        PLATFORM,
        "orders",
        "سفارش‌ها",
        (
            ("order.view", "مشاهده سفارش‌ها"),
            ("order.cancel", "لغو سفارش", S),
            ("order.refund", "بازپرداخت سفارش", S),
            ("dispute.view", "مشاهده اختلاف‌ها"),
            ("dispute.resolve", "حل اختلاف", S),
        ),
    ),
    build_module(
        PLATFORM,
        "inventory",
        "انبار",
        (
            ("stock.view", "مشاهده موجودی"),
            ("stock.adjust", "اصلاح موجودی", S),
            ("movement.view", "مشاهده گردش انبار"),
        ),
    ),
    build_module(
        PLATFORM,
        "accounting",
        "حسابداری مرکزی",
        (
            ("account.view", "مشاهده سرفصل‌های حسابداری"),
            ("account.manage", "مدیریت سرفصل‌های حسابداری", S),
            ("journal.view", "مشاهده اسناد حسابداری"),
            ("journal.create", "ثبت سند حسابداری"),
            ("journal.reverse", "برگشت سند حسابداری", S),
            ("period.view", "مشاهده دوره‌های مالی"),
            ("period.close", "بستن دوره مالی", S),
        ),
    ),
    build_module(
        PLATFORM,
        "settlements",
        "تسویه‌ها و کمیسیون",
        (
            ("commission.view", "مشاهده کمیسیون‌ها"),
            ("commission.manage", "تعیین نرخ کمیسیون", S),
            ("settlement.view", "مشاهده تسویه‌ها"),
            ("settlement.approve", "تأیید تسویه", S),
            ("payout.view", "مشاهده برداشت‌ها"),
            ("payout.process", "پرداخت برداشت فروشندگان", S),
        ),
    ),
    build_module(
        PLATFORM,
        "marketing",
        "بازاریابی",
        (
            ("campaign.view", "مشاهده کمپین‌ها"),
            ("campaign.manage", "مدیریت کمپین‌ها"),
            ("coupon.view", "مشاهده کدهای تخفیف"),
            ("coupon.manage", "مدیریت کدهای تخفیف"),
            ("discount.view", "مشاهدهٔ تخفیف‌های پلتفرم"),
            ("discount.manage", "مدیریت تخفیف‌های پلتفرم", S),
        ),
    ),
    build_module(
        PLATFORM,
        "support",
        "پشتیبانی",
        (
            ("ticket.view", "مشاهده تیکت‌ها"),
            ("ticket.reply", "پاسخ به تیکت"),
            ("ticket.assign", "ارجاع تیکت"),
            ("ticket.close", "بستن تیکت"),
        ),
    ),
    build_module(
        PLATFORM,
        "settings",
        "تنظیمات پلتفرم",
        (
            ("setting.view", "مشاهده تنظیمات"),
            ("setting.update", "ویرایش تنظیمات", S),
            ("gateway.manage", "مدیریت درگاه‌های پرداخت", S),
            ("shipping.manage", "مدیریت روش‌های ارسال"),
        ),
    ),
    build_module(
        PLATFORM,
        "reports",
        "گزارش‌ها",
        (
            ("sales.view", "گزارش فروش پلتفرم"),
            ("financial.view", "گزارش‌های مالی", S),
            ("data.export", "خروجی گرفتن از داده‌ها", S),
        ),
    ),
    build_module(
        PLATFORM,
        "pricing",
        "ارز و نرخ ارز",
        (
            ("currency.view", "مشاهده ارزها"),
            ("currency.manage", "مدیریت ارزها", S),
            ("exchange_rate.view", "مشاهده نرخ ارزها"),
            ("exchange_rate.manage", "ثبت نرخ ارز", S),
        ),
    ),
)