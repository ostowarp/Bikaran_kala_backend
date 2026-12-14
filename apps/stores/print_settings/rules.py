"""قواعد تنظیمات چاپ فاکتور و رسید.

اینجا فقط «چه چیزی مجاز است» و «مقدار پیش‌فرض چیست» نوشته می‌شود.
خود داده‌ها (نام فروشگاه، تلفن، آدرس و ...) از جای دیگر خوانده می‌شوند
و در تنظیمات چاپ کپی نمی‌شوند.
"""

import copy
import json

MAX_CONFIG_BYTES = 20 * 1024
TITLE_MAX_LENGTH = 100
FOOTER_MAX_LENGTH = 500

INVOICE_PAPER_SIZES = ("a4", "a5")
RECEIPT_PAPER_SIZES = ("80mm", "58mm")
COPY_CHOICES = ("seller", "buyer")
HEX_COLOR_REGEX = r"^#[0-9a-fA-F]{6}$"

_DEFAULT_CONFIG = {
    "invoice": {
        "title": "فاکتور فروش",
        "paper_size": "a4",
        "line_color": "#000000",
        "copies": ["buyer"],
        "show_logo": True,
        "show_stamp": True,
        "show_store_name": True,
        "show_seller_name": True,
        "show_economic_code": False,
        "show_postal_code": False,
        "show_phone": True,
        "show_address": True,
        "show_qr_code": False,
        "show_barcode": True,
        "show_buyer_info": True,
        "show_tax": True,
        "show_order_note": True,
        "show_line_image": False,
        "show_line_barcode": False,
        "show_line_sku": False,
        "footer_text": "",
    },
    "receipt": {
        "title": "رسید فروش",
        "paper_size": "80mm",
        "copies": ["buyer"],
        "show_logo": True,
        "show_stamp": False,
        "show_store_name": True,
        "show_seller_name": False,
        "show_economic_code": False,
        "show_postal_code": False,
        "show_phone": True,
        "show_address": True,
        "show_qr_code": False,
        "show_barcode": True,
        "show_buyer_info": False,
        "show_tax": True,
        "show_order_note": True,
        "show_cashier_name": True,
        "footer_text": "",
    },
}


def default_config():
    """یک نسخهٔ مستقل از تنظیمات پیش‌فرض (تغییر آن به بقیه اثر نمی‌گذارد)."""
    return copy.deepcopy(_DEFAULT_CONFIG)


def merge_with_defaults(data):
    """کلیدهای ننوشته را با مقدار پیش‌فرض پر می‌کند و ورودی را عوض نمی‌کند."""
    config = default_config()
    for section in config:
        config[section].update(copy.deepcopy(data.get(section, {})))
    return config


def config_size_bytes(config):
    """اندازهٔ config بر حسب بایت (فارسی در UTF-8 دو بایت به ازای هر حرف)."""
    return len(json.dumps(config, ensure_ascii=False).encode("utf-8"))