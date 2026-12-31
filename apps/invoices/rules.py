"""Business rules for invoices and platform print configuration.

Pure functions and constants; no database access here.
"""
import copy
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from apps.accounts.identifiers import normalize_phone_number

KIND_PURCHASE = "purchase"
KIND_SALE = "sale"
KIND_POS = "pos"
KIND_ONLINE = "online"
ALL_KINDS = (KIND_PURCHASE, KIND_SALE, KIND_POS, KIND_ONLINE)
STORE_KINDS = (KIND_PURCHASE, KIND_SALE, KIND_POS)

ISSUER_STORE = "store"
ISSUER_PLATFORM = "platform"
ALL_ISSUERS = (ISSUER_STORE, ISSUER_PLATFORM)

STATUS_ISSUED = "issued"
STATUS_VOID = "void"
ALL_STATUSES = (STATUS_ISSUED, STATUS_VOID)

MAX_NAME_LENGTH = 150
MAX_PHONE_LENGTH = 20
MAX_NOTE_LENGTH = 1000
MAX_ADDRESS_LENGTH = 500
MAX_POSTAL_CODE_LENGTH = 10
MAX_ECONOMIC_CODE_LENGTH = 20
MAX_PROVINCE_CITY_LENGTH = 100
MAX_BUYER_NAME_LENGTH = 2 * MAX_NAME_LENGTH + 1
MAX_METHOD_LENGTH = 100
MAX_LINES_PER_INVOICE = 500

MAX_CONFIG_BYTES = 20 * 1024
TITLE_MAX_LENGTH = 100
FOOTER_MAX_LENGTH = 500
HEX_COLOR_REGEX = r"^#[0-9a-fA-F]{6}$"
INVOICE_PAPER_SIZES = ("a4", "a5")
COPY_CHOICES = ("platform", "seller", "buyer")

DECIMAL_PLACES_QTY = 3
DECIMAL_PLACES_PERCENT = 2
MAX_QUANTITY = Decimal("999999999.999")
MAX_UNIT_PRICE = Decimal("99999999999999")
MAX_LINE_AMOUNT = Decimal("1000000000000000")
MAX_TAX_PERCENT = Decimal("100.00")
MAX_MANUAL_NAME_LENGTH = 255
MAX_UNIT_NAME_LENGTH = 100

_SPACES = re.compile(r"\s+")
_HEX_RE = re.compile(HEX_COLOR_REGEX)
_STEP_QTY = Decimal(1).scaleb(-DECIMAL_PLACES_QTY)
_STEP_PERCENT = Decimal(1).scaleb(-DECIMAL_PLACES_PERCENT)
_ONE_RIAL = Decimal("1")
_HUNDRED = Decimal("100")


class InvoiceRuleError(ValueError):
    """An invoice domain rule is broken. Persian message is safe to show."""


_DEFAULT_PLATFORM_CONFIG = {
    "invoice": {
        "title": "فاکتور فروش",
        "paper_size": "a4",
        "line_color": "#000000",
        "show_logo": True,
        "show_economic_code": False,
        "show_postal_code": True,
        "show_phone": True,
        "show_address": True,
        "show_qr_code": False,
        "show_barcode": True,
        "show_buyer_info": True,
        "show_seller_store_column": True,
        "show_tax": True,
        "show_order_note": True,
        "show_line_image": False,
        "show_line_barcode": False,
        "show_line_sku": False,
        "footer_text": "",
        "copies": ["buyer"],
    }
}


def default_platform_config():
    """Return a deep copy of the platform invoice print configuration."""
    return copy.deepcopy(_DEFAULT_PLATFORM_CONFIG)


def config_size_bytes(config):
    """Size in bytes of JSON-encoded configuration (UTF-8)."""
    return len(json.dumps(config, ensure_ascii=False).encode("utf-8"))


def merge_platform_defaults(data):
    """Fill missing platform print keys from default configuration."""
    base = default_platform_config()
    incoming = data if isinstance(data, dict) else {}
    if "invoice" in incoming and isinstance(incoming["invoice"], dict):
        base["invoice"].update(incoming["invoice"])
    return base


def _check_copies(value):
    if not isinstance(value, list) or not value:
        raise InvoiceRuleError("حداقل یک نسخه برای چاپ لازم است.")
    for item in value:
        if item not in COPY_CHOICES:
            raise InvoiceRuleError("نسخه چاپی نامعتبر است.")
    if len(set(value)) != len(value):
        raise InvoiceRuleError("نسخه چاپی تکراری است.")


def validate_platform_print_config(config):
    """Validate platform print configuration and return the merged dict."""
    if not isinstance(config, dict):
        raise InvoiceRuleError("تنظیمات چاپ باید یک شیء باشد.")
    merged = merge_platform_defaults(config)
    if config_size_bytes(merged) > MAX_CONFIG_BYTES:
        raise InvoiceRuleError("حجم تنظیمات چاپ بیش از حد مجاز است.")
    inv = merged.get("invoice")
    if not isinstance(inv, dict):
        raise InvoiceRuleError("بخش فاکتور در تنظیمات چاپ نامعتبر است.")
    title = str(inv.get("title") or "").strip()
    if not title:
        raise InvoiceRuleError("عنوان فاکتور الزامی است.")
    if len(title) > TITLE_MAX_LENGTH:
        raise InvoiceRuleError(
            f"عنوان فاکتور حداکثر {TITLE_MAX_LENGTH} نویسه است."
        )
    paper = inv.get("paper_size")
    if paper not in INVOICE_PAPER_SIZES:
        raise InvoiceRuleError("اندازه کاغذ نامعتبر است.")
    color = str(inv.get("line_color") or "")
    if not _HEX_RE.match(color):
        raise InvoiceRuleError("رنگ خط باید کد هگز معتبر باشد.")
    footer = str(inv.get("footer_text") or "")
    if len(footer) > FOOTER_MAX_LENGTH:
        raise InvoiceRuleError(
            f"متن پایین صفحه حداکثر {FOOTER_MAX_LENGTH} نویسه است."
        )
    for key in (
        "show_logo",
        "show_economic_code",
        "show_postal_code",
        "show_phone",
        "show_address",
        "show_qr_code",
        "show_barcode",
        "show_buyer_info",
        "show_seller_store_column",
        "show_tax",
        "show_order_note",
        "show_line_image",
        "show_line_barcode",
        "show_line_sku",
    ):
        if not isinstance(inv.get(key), bool):
            raise InvoiceRuleError(f"گزینه {key} باید بولی باشد.")
    allowed = _DEFAULT_PLATFORM_CONFIG["invoice"]
    unknown = sorted(set(inv) - set(allowed))
    if unknown:
        raise InvoiceRuleError(
            "کلید ناشناخته در تنظیمات چاپ: " + ", ".join(unknown)
        )
    _check_copies(inv.get("copies"))
    return merged


def clean_text(value, *, label, max_length, required=False):
    """Trim text and collapse repeated whitespace."""
    text = _SPACES.sub(" ", str(value or "")).strip()
    if not text:
        if required:
            raise InvoiceRuleError(f"{label} الزامی است.")
        return ""
    if len(text) > max_length:
        raise InvoiceRuleError(
            f"{label} نباید بیشتر از {max_length} نویسه باشد."
        )
    return text


def clean_manual_name(value):
    """Validate the name of a manual line: required, up to 255 chars."""
    return clean_text(
        value,
        label="نام ردیف",
        max_length=MAX_MANUAL_NAME_LENGTH,
        required=True,
    )


def clean_unit_name(value):
    """Validate the optional unit name of a manual line."""
    return clean_text(
        value,
        label="واحد",
        max_length=MAX_UNIT_NAME_LENGTH,
    )


def clean_quantity(value, *, allows_decimal=True):
    """Validate positive item quantity with up to 3 decimal places."""
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise InvoiceRuleError("تعداد معتبر نیست.")
    try:
        qty = Decimal(text)
    except InvalidOperation:
        raise InvoiceRuleError("تعداد معتبر نیست.") from None
    if not qty.is_finite() or qty <= 0:
        raise InvoiceRuleError("تعداد باید عددی مثبت باشد.")
    if qty > MAX_QUANTITY:
        raise InvoiceRuleError("تعداد بیش از حد مجاز است.")
    if qty.normalize().as_tuple().exponent < -DECIMAL_PLACES_QTY:
        raise InvoiceRuleError(
            f"تعداد حداکثر {DECIMAL_PLACES_QTY} رقم اعشار دارد."
        )
    if not allows_decimal and qty != qty.to_integral_value():
        raise InvoiceRuleError("برای این کالا فقط عدد صحیح مجاز است.")
    return qty.quantize(_STEP_QTY)


def clean_unit_price(value):
    """Validate non-negative integer unit price in rials."""
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise InvoiceRuleError("قیمت واحد معتبر نیست.")
    try:
        price = Decimal(text)
    except InvalidOperation:
        raise InvoiceRuleError("قیمت واحد معتبر نیست.") from None
    if not price.is_finite() or price < 0:
        raise InvoiceRuleError("قیمت واحد باید عددی نامنفی باشد.")
    if price != price.to_integral_value():
        raise InvoiceRuleError("قیمت واحد در ریال باید عدد صحیح باشد.")
    if price > MAX_UNIT_PRICE:
        raise InvoiceRuleError("قیمت واحد بیش از حد مجاز است.")
    return price.quantize(_ONE_RIAL)


def clean_discount_amount(value, *, max_allowed):
    """Validate non-negative discount amount in rials within bounds."""
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise InvoiceRuleError("مبلغ تخفیف معتبر نیست.")
    try:
        discount = Decimal(text)
    except InvalidOperation:
        raise InvoiceRuleError("مبلغ تخفیف معتبر نیست.") from None
    if not discount.is_finite() or discount < 0:
        raise InvoiceRuleError("مبلغ تخفیف باید عددی نامنفی باشد.")
    if discount != discount.to_integral_value():
        raise InvoiceRuleError("مبلغ تخفیف باید عدد صحیح باشد.")
    if discount > max_allowed:
        raise InvoiceRuleError(
            "مبلغ تخفیف نمی‌تواند از مبلغ پایه بیشتر باشد."
        )
    return discount.quantize(_ONE_RIAL)


def clean_tax_percent(value):
    """Validate tax percent between 0 and 100 with up to 2 decimal places."""
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise InvoiceRuleError("درصد مالیات معتبر نیست.")
    try:
        percent = Decimal(text)
    except InvalidOperation:
        raise InvoiceRuleError("درصد مالیات معتبر نیست.") from None
    if not percent.is_finite() or percent < 0:
        raise InvoiceRuleError("درصد مالیات باید نامنفی باشد.")
    if percent > MAX_TAX_PERCENT:
        raise InvoiceRuleError("درصد مالیات نمی‌تواند بیشتر از ۱۰۰ باشد.")
    if percent.normalize().as_tuple().exponent < -DECIMAL_PLACES_PERCENT:
        raise InvoiceRuleError(
            f"درصد مالیات حداکثر {DECIMAL_PLACES_PERCENT} رقم اعشار دارد."
        )
    return percent.quantize(_STEP_PERCENT)


def round_rial(amount):
    """Round a decimal amount to the nearest rial using ROUND_HALF_UP."""
    return amount.quantize(_ONE_RIAL, rounding=ROUND_HALF_UP)


def calculate_line_amounts(
    *,
    quantity,
    unit_price,
    discount_amount=0,
    coupon_discount_amount=0,
    tax_percent=0,
    prices_include_tax=False,
    allows_decimal=True,
):
    """Calculate rial amounts for a single invoice line.

    Rounds intermediate tax and base rials with ROUND_HALF_UP.
    Returns a dict with:
        base_amount, discount_amount, coupon_discount_amount, net_amount,
        tax_percent, tax_amount, line_total
    """
    qty = clean_quantity(quantity, allows_decimal=allows_decimal)
    price = clean_unit_price(unit_price)
    base = round_rial(qty * price)
    if base > MAX_LINE_AMOUNT:
        raise InvoiceRuleError("مبلغ ردیف بیش از حد مجاز است.")
    discount = clean_discount_amount(discount_amount, max_allowed=base)
    coupon_discount = clean_discount_amount(coupon_discount_amount, max_allowed=base - discount)
    tax_pct = clean_tax_percent(tax_percent)
    net_after_discount = base - discount - coupon_discount

    if prices_include_tax:
        if tax_pct == 0:
            tax_amt = Decimal("0")
        else:
            tax_amt = round_rial(
                net_after_discount * tax_pct / (_HUNDRED + tax_pct)
            )
        line_total = net_after_discount
        net_amount = line_total - tax_amt
    else:
        net_amount = net_after_discount
        if tax_pct == 0:
            tax_amt = Decimal("0")
        else:
            tax_amt = round_rial(net_amount * (tax_pct / _HUNDRED))
        line_total = net_amount + tax_amt

    return {
        "base_amount": base,
        "discount_amount": discount,
        "coupon_discount_amount": coupon_discount,
        "net_amount": net_amount,
        "tax_percent": tax_pct,
        "tax_amount": tax_amt,
        "line_total": line_total,
    }


def validate_invoice_header(
    *,
    kind,
    issuer_type,
    store_id,
    warehouse_store_id,
    party_id=None,
    buyer_id=None,
    buyer_name=None,
    buyer_phone=None,
    shipping_method=None,
    payment_method=None,
):
    """Validate consistency of invoice header fields."""
    if kind not in ALL_KINDS:
        raise InvoiceRuleError("نوع فاکتور نامعتبر است.")
    if issuer_type not in ALL_ISSUERS:
        raise InvoiceRuleError("نوع صادرکننده نامعتبر است.")

    if kind == KIND_ONLINE:
        if issuer_type != ISSUER_PLATFORM:
            raise InvoiceRuleError(
                "فاکتور سفارش آنلاین همیشه توسط پلتفرم صادر می‌شود."
            )
        if store_id is not None:
            raise InvoiceRuleError(
                "فاکتور سفارش آنلاین فروشگاه صادرکننده ندارد."
            )
        if party_id is not None:
            raise InvoiceRuleError(
                "طرف‌حساب فاکتور آنلاین نباید از جدول مشتریان فروشگاه باشد."
            )
        if buyer_id is None:
            raise InvoiceRuleError(
                "خریدار فاکتور آنلاین الزامی است."
            )
    else:
        if issuer_type != ISSUER_STORE:
            raise InvoiceRuleError(
                "فاکتورهای فروشگاهی باید توسط فروشگاه صادر شوند."
            )
        if store_id is None:
            raise InvoiceRuleError("فروشگاه صادرکننده الزامی است.")
        if buyer_name or buyer_phone or shipping_method or payment_method:
            raise InvoiceRuleError(
                "اطلاعات خریدار، روش ارسال و روش پرداخت "
                "فقط در فاکتورهای آنلاین مجاز است."
            )
        if buyer_id is not None:
            raise InvoiceRuleError(
                "خریدار آنلاین فقط در فاکتورهای آنلاین مجاز است."
            )

    if kind == KIND_POS and party_id is not None:
        raise InvoiceRuleError("فروش صندوق طرف‌حساب ندارد.")

    if kind == KIND_PURCHASE:
        if warehouse_store_id not in (None, store_id):
            raise InvoiceRuleError(
                "رسید خرید فقط در انبار فروشگاه یا انبار مرکزی مجاز است."
            )


def validate_line_warehouse(
    *,
    kind,
    store_id,
    warehouse_id,
    warehouse_store_id=None,
    warehouse_is_active=None,
):
    """Validate the warehouse of a single invoice line."""
    if kind not in ALL_KINDS:
        raise InvoiceRuleError("نوع فاکتور نامعتبر است.")
    if kind == KIND_PURCHASE:
        if warehouse_id is not None:
            raise InvoiceRuleError(
                "انبار رسید خرید در سربرگ فاکتور ثبت می‌شود نه در ردیف."
            )
        return
    if warehouse_id is None:
        if kind == KIND_ONLINE:
            raise InvoiceRuleError("انبار ردیف سفارش آنلاین الزامی است.")
        raise InvoiceRuleError("انبار ردیف فروش الزامی است.")
    if kind in (KIND_SALE, KIND_POS):
        if store_id is None or warehouse_store_id != store_id:
            raise InvoiceRuleError(
                "فروش حضوری فقط از انبار متعلق به همان فروشگاه مجاز است."
            )
    if not warehouse_is_active:
        raise InvoiceRuleError("انبار غیرفعال است.")


_MOBILE_RE = re.compile(r"09[0-9]{9}")


def _clean_mobile(value, *, label):
    """Return a mobile number as 09xxxxxxxxx or raise InvoiceRuleError."""
    mobile = normalize_phone_number(str(value or ""))
    if not _MOBILE_RE.fullmatch(mobile):
        raise InvoiceRuleError(
            f"{label} باید یک شماره موبایل معتبر باشد، مانند 09121234567."
        )
    return mobile


def validate_receiver(
    *, name, phone, province, city, address, postal_code=None
):
    """Clean the receiver of an online invoice.

    The result uses the column names of Invoice, so it can be passed to
    Invoice(...) as it is. Only the postal code may be empty. The phone
    must be an Iranian mobile number and is stored as 09xxxxxxxxx.
    """
    return {
        "counterparty_name": clean_text(
            name,
            label="نام تحویل‌گیرنده",
            max_length=MAX_NAME_LENGTH,
            required=True,
        ),
        "counterparty_phone": _clean_mobile(
            phone, label="شماره تماس تحویل‌گیرنده"
        ),
        "delivery_province": clean_text(
            province,
            label="استان",
            max_length=MAX_PROVINCE_CITY_LENGTH,
            required=True,
        ),
        "delivery_city": clean_text(
            city,
            label="شهر",
            max_length=MAX_PROVINCE_CITY_LENGTH,
            required=True,
        ),
        "delivery_address": clean_text(
            address,
            label="آدرس",
            max_length=MAX_ADDRESS_LENGTH,
            required=True,
        ),
        "delivery_postal_code": clean_text(
            postal_code,
            label="کد پستی",
            max_length=MAX_POSTAL_CODE_LENGTH,
        ),
    }


def clean_platform_profile(
    *, name, address="", phone="", postal_code="", economic_code=""
):
    """Clean the identity of the platform. Only the name is required.

    The result uses the column names of PlatformProfile, so it can be
    passed to update_or_create(defaults=...) as it is.
    """
    return {
        "name": clean_text(
            name,
            label="نام پلتفرم",
            max_length=MAX_NAME_LENGTH,
            required=True,
        ),
        "address": clean_text(
            address, label="آدرس", max_length=MAX_ADDRESS_LENGTH
        ),
        "phone": clean_text(
            phone, label="تلفن", max_length=MAX_PHONE_LENGTH
        ),
        "postal_code": clean_text(
            postal_code, label="کد پستی", max_length=MAX_POSTAL_CODE_LENGTH
        ),
        "economic_code": clean_text(
            economic_code,
            label="کد اقتصادی",
            max_length=MAX_ECONOMIC_CODE_LENGTH,
        ),
    }
