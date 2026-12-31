"""Write operations of the invoices: numbering and issuing."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant, StoreProduct, VariantBarcode
from apps.core.audit import log_event
from apps.inventory.stock import services as stock_services
from apps.pricing.models import StorePricingSettings
from apps.pricing.shipping.quote import get_shipping_quote
from apps.pricing.taxes.selectors import (
    IN_STORE,
    ONLINE,
    get_current_tax_rate,
)
from apps.sellers.models import SellerLegalInfo
from apps.stores.models import StoreStatus

from . import rules
from .models import (
    Invoice,
    InvoiceCounter,
    InvoiceLine,
    PlatformProfile,
    PurchaseReceipt,
)

ISSUED = "invoice.issued"
PURCHASE_RECEIVED = "invoice.purchase_received"
RECEIPT_REFERENCE_TYPE = "invoices.invoice"
PLATFORM_PROFILE_ID = 1

_COUNTER_NAMES = (
    "invoice_counter_store_kind_uniq",
    "invoice_counter_platform_uniq",
)
_ISSUER_FIELDS = (
    "issuer_name",
    "issuer_address",
    "issuer_phone",
    "issuer_postal_code",
    "issuer_economic_code",
)
_LINE_KEYS = frozenset(
    (
        "variant",
        "quantity",
        "unit_price",
        "discount_amount",
        "coupon_discount_amount",
        "seller_store",
        "warehouse",
    )
)
_MANUAL_KEYS = frozenset(
    ("name", "quantity", "unit_price", "unit_name", "tax_percent")
)
_RECEIVER_KEYS = frozenset(
    ("name", "phone", "province", "city", "address", "postal_code")
)


def _error(field, message):
    return ValidationError({field: [message]})


def _check(field, func, *args, **kwargs):
    """Run a rules function and turn its InvoiceRuleError into a 400."""
    try:
        return func(*args, **kwargs)
    except rules.InvoiceRuleError as exc:
        raise _error(field, str(exc)) from exc


def _locked_counter(store_id, kind):
    lookup = {"store_id": store_id, "kind": kind}
    queryset = InvoiceCounter.objects.select_for_update()
    counter = queryset.filter(**lookup).first()
    if counter is not None:
        return counter
    try:
        with transaction.atomic():
            InvoiceCounter.objects.create(**lookup)
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        name = getattr(diag, "constraint_name", None)
        if name not in _COUNTER_NAMES:
            raise
    return queryset.get(**lookup)


def next_number(store, kind):
    """Return the next number of (store, kind); no store = platform."""
    if kind not in rules.ALL_KINDS:
        raise ValueError(f"Unknown invoice kind: {kind!r}")
    if (kind == rules.KIND_ONLINE) != (store is None):
        raise ValueError("Only online invoices use the platform counter.")
    store_id = None if store is None else store.pk
    with transaction.atomic():
        counter = _locked_counter(store_id, kind)
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
    return counter.last_number


def _store_economic_code(store):
    """Economic code of the store seller; empty when not recorded."""
    code = (
        SellerLegalInfo.objects.filter(seller_id=store.seller_id)
        .values_list("economic_code", flat=True)
        .first()
    )
    return (code or "").strip()


def _issuer_values(store):
    """Frozen identity of the issuer: the store, or the platform."""
    if store is None:
        row = PlatformProfile.objects.filter(pk=PLATFORM_PROFILE_ID).first()
        if row is None or not row.name.strip():
            raise _error("invoice", "مشخصات پلتفرم هنوز ثبت نشده است.")
        source = (
            row.name,
            row.address,
            row.phone,
            row.postal_code,
            row.economic_code,
        )
    else:
        source = (
            store.name,
            store.address,
            store.phone_number,
            store.postal_code,
            _store_economic_code(store),
        )
    return dict(zip(_ISSUER_FIELDS, source))


def _party_values(kind, store, party):
    """Check the party of a store invoice; return its frozen copy."""
    if party.store_id != store.pk:
        raise _error("party", "طرف‌حساب متعلق به این فروشگاه نیست.")
    if not party.is_active:
        raise _error("party", "طرف‌حساب غیرفعال است.")
    if kind == rules.KIND_PURCHASE and not party.is_supplier:
        raise _error("party", "طرف‌حساب خرید باید تأمین‌کننده باشد.")
    if kind == rules.KIND_SALE and not party.is_customer:
        raise _error("party", "طرف‌حساب فروش باید مشتری باشد.")
    return {
        "counterparty_name": _check(
            "party",
            rules.clean_text,
            party.name,
            label="نام طرف‌حساب",
            max_length=rules.MAX_NAME_LENGTH,
        ),
        "counterparty_phone": _check(
            "party",
            rules.clean_text,
            party.phone,
            label="تلفن طرف‌حساب",
            max_length=rules.MAX_PHONE_LENGTH,
        ),
    }


def _online_values(buyer, receiver, shipping_method, payment_method):
    """Frozen buyer, receiver and labels of an online invoice."""
    if not isinstance(receiver, dict):
        raise _error("receiver", "اطلاعات تحویل‌گیرنده الزامی است.")
    unknown = sorted(str(key) for key in set(receiver) - _RECEIVER_KEYS)
    if unknown:
        raise _error("receiver", "فیلد ناشناخته: " + ", ".join(unknown))
    values = _check(
        "receiver",
        rules.validate_receiver,
        **{key: receiver.get(key) for key in _RECEIVER_KEYS},
    )
    values.update(
        buyer=buyer,
        buyer_name=buyer.full_name,
        buyer_phone=buyer.phone_number or "",
        shipping_method=_check(
            "shipping_method",
            rules.clean_text,
            shipping_method,
            label="روش ارسال",
            max_length=rules.MAX_METHOD_LENGTH,
        ),
        payment_method=_check(
            "payment_method",
            rules.clean_text,
            payment_method,
            label="روش پرداخت",
            max_length=rules.MAX_METHOD_LENGTH,
        ),
    )
    return values


def _header_values(
    *,
    kind,
    store,
    warehouse,
    party,
    buyer,
    receiver,
    shipping_method,
    payment_method,
    prices_include_tax,
):
    """Check the header; return the frozen text columns of the invoice."""
    online = kind == rules.KIND_ONLINE
    _check(
        "invoice",
        rules.validate_invoice_header,
        kind=kind,
        issuer_type=rules.ISSUER_PLATFORM if online else rules.ISSUER_STORE,
        store_id=None if store is None else store.pk,
        warehouse_store_id=None if warehouse is None else warehouse.store_id,
        party_id=None if party is None else party.pk,
        buyer_id=None if buyer is None else buyer.pk,
        shipping_method=shipping_method,
        payment_method=payment_method,
    )
    if not online:
        if receiver is not None:
            raise _error(
                "receiver", "تحویل‌گیرنده فقط برای فاکتور آنلاین است."
            )
        if prices_include_tax is not None:
            raise _error(
                "prices_include_tax",
                "این گزینه فقط برای فاکتور آنلاین است.",
            )
        if store.status == StoreStatus.SUSPENDED:
            raise _error(
                "store", "فروشگاه معلق است و فاکتور صادر نمی‌کند."
            )
    if kind == rules.KIND_PURCHASE:
        if warehouse is None:
            raise _error("warehouse", "انبار رسید خرید الزامی است.")
        if not warehouse.is_active:
            raise _error("warehouse", "انبار غیرفعال است.")
    elif warehouse is not None:
        raise _error(
            "warehouse", "انبار فاکتور فروش در هر ردیف مشخص می‌شود."
        )
    values = _issuer_values(None if online else store)
    if online:
        values.update(
            _online_values(buyer, receiver, shipping_method, payment_method)
        )
    elif party is not None:
        values.update(_party_values(kind, store, party))
    return values


def _clean_note(note):
    text = str(note or "").strip()
    if len(text) > rules.MAX_NOTE_LENGTH:
        raise _error(
            "note",
            f"یادداشت نباید بیشتر از {rules.MAX_NOTE_LENGTH} نویسه باشد.",
        )
    return text


def _read_manual_line(number, raw):
    """Check the shape of a line without a variant (a service)."""
    unknown = sorted(str(key) for key in set(raw) - _MANUAL_KEYS)
    if unknown:
        raise rules.InvoiceRuleError(
            "فیلد ناشناخته: " + ", ".join(unknown)
        )
    for key in ("quantity", "unit_price"):
        if raw.get(key) is None:
            raise rules.InvoiceRuleError(f"فیلد {key} الزامی است.")
    percent = raw.get("tax_percent")
    return {
        "number": number,
        "variant": None,
        "name": rules.clean_manual_name(raw["name"]),
        "unit_name": rules.clean_unit_name(raw.get("unit_name")),
        "quantity": raw["quantity"],
        "unit_price": raw["unit_price"],
        "tax_percent": 0 if percent is None else percent,
        "discount": 0,
        "seller": None,
        "warehouse": None,
    }


def _read_line(number, raw, online, allow_manual=False):
    """Check the shape of one line; return its values."""
    if not isinstance(raw, dict):
        raise rules.InvoiceRuleError("ساختار ردیف معتبر نیست.")
    if "name" in raw:
        if not allow_manual:
            raise rules.InvoiceRuleError(
                "ردیف بدون کالا فقط در فروش حضوری مجاز است."
            )
        return _read_manual_line(number, raw)
    unknown = sorted(str(key) for key in set(raw) - _LINE_KEYS)
    if unknown:
        raise rules.InvoiceRuleError("فیلد ناشناخته: " + ", ".join(unknown))
    variant = raw.get("variant")
    if getattr(variant, "pk", None) is None:
        raise rules.InvoiceRuleError("کالا معتبر نیست.")
    for key in ("quantity", "unit_price"):
        if raw.get(key) is None:
            raise rules.InvoiceRuleError(f"فیلد {key} الزامی است.")
    seller = raw.get("seller_store")
    if seller is not None and not online:
        raise rules.InvoiceRuleError(
            "فروشگاه فروشنده فقط در فاکتور آنلاین مجاز است."
        )
    warehouse = raw.get("warehouse")
    if warehouse is not None and getattr(warehouse, "pk", None) is None:
        raise rules.InvoiceRuleError("انبار معتبر نیست.")
    discount = raw.get("discount_amount")
    coupon_discount = raw.get("coupon_discount_amount")
    return {
        "number": number,
        "variant": variant,
        "quantity": raw["quantity"],
        "unit_price": raw["unit_price"],
        "discount": 0 if discount is None else discount,
        "coupon_discount": 0 if coupon_discount is None else coupon_discount,
        "seller": seller,
        "warehouse": warehouse,
    }


def _read_lines(lines, online, allow_manual=False):
    """Check the count and the shape of the lines; return (entries, errors)."""
    if not isinstance(lines, (list, tuple)) or not lines:
        raise _error("lines", "فاکتور باید حداقل یک ردیف داشته باشد.")
    if len(lines) > rules.MAX_LINES_PER_INVOICE:
        raise _error(
            "lines",
            f"فاکتور حداکثر {rules.MAX_LINES_PER_INVOICE} ردیف دارد.",
        )
    entries, errors = [], []
    for number, raw in enumerate(lines, start=1):
        try:
            entries.append(
                _read_line(number, raw, online, allow_manual)
            )
        except rules.InvoiceRuleError as exc:
            errors.append((number, f"ردیف {number}: {exc}"))
    return entries, errors


def _load_barcodes(variant_ids):
    """Read the primary barcode code of each variant in 1 query."""
    links = VariantBarcode.objects.filter(
        variant_id__in=variant_ids, is_primary=True
    ).values_list("variant_id", "barcode__code")
    return dict(links)


def _load_sources(entries, sellers):
    """Read variants, store products and pricing settings in 3 queries."""
    variant_ids = {entry["variant"].pk for entry in entries}
    variants = ProductVariant.objects.select_related(
        "product__unit"
    ).in_bulk(variant_ids)
    products = {
        (sp.store_id, sp.variant_id): sp
        for sp in StoreProduct.objects.filter(
            store_id__in=sellers, variant_id__in=variant_ids
        ).select_related("tax_class")
    }
    configs = {
        cfg.store_id: cfg
        for cfg in StorePricingSettings.objects.filter(
            store_id__in=sellers
        ).select_related("default_tax_class")
    }
    return variants, products, configs


def _resolve_product(entry, seller, online, variants, products):
    variant = variants.get(entry["variant"].pk)
    if variant is None:
        raise rules.InvoiceRuleError("کالا پیدا نشد.")
    if seller is None:
        return variant, None
    store_product = products.get((seller.pk, variant.pk))
    if store_product is None:
        raise rules.InvoiceRuleError(
            "این کالا در فروشگاه فروشنده تعریف نشده است."
        )
    if not online and not store_product.is_active:
        raise rules.InvoiceRuleError("این کالا در فروشگاه غیرفعال است.")
    return variant, store_product


def _tax_percent(store_product, seller, configs, channel, at, cache):
    """Tax class of the product, else the default of the seller, else 0."""
    tax_class = None if store_product is None else store_product.tax_class
    if tax_class is None and seller is not None:
        config = configs.get(seller.pk)
        tax_class = None if config is None else config.default_tax_class
    if tax_class is None:
        return Decimal("0")
    if tax_class.pk not in cache:
        rate = get_current_tax_rate(tax_class, channel, at)
        cache[tax_class.pk] = Decimal("0") if rate is None else rate
    return cache[tax_class.pk]


def _make_line(
    entry, seller, variant, store_product, percent, include_tax,
    barcode="",
):
    unit = variant.product.unit
    allows_decimal = False if unit is None else unit.allows_decimal
    quantity = rules.clean_quantity(
        entry["quantity"], allows_decimal=allows_decimal
    )
    price = rules.clean_unit_price(entry["unit_price"])
    amounts = rules.calculate_line_amounts(
        quantity=quantity,
        unit_price=price,
        discount_amount=entry["discount"],
        coupon_discount_amount=entry.get("coupon_discount", 0),
        tax_percent=percent,
        prices_include_tax=include_tax,
        allows_decimal=allows_decimal,
    )
    return InvoiceLine(
        position=entry["number"],
        variant=variant,
        seller_store=seller,
        product_name=variant.product.name,
        variant_name=variant.name,
        sku="" if store_product is None else store_product.sku,
        barcode=barcode,
        unit_name="" if unit is None else unit.name,
        seller_store_name="" if seller is None else seller.name,
        warehouse=entry["warehouse"],
        warehouse_name=(
            "" if entry["warehouse"] is None else entry["warehouse"].name
        ),
        quantity=quantity,
        unit_price=int(price),
        discount_amount=int(amounts["discount_amount"]),
        coupon_discount_amount=int(entry.get("coupon_discount", 0) or 0),
        tax_percent=amounts["tax_percent"],
        tax_amount=int(amounts["tax_amount"]),
        line_total=int(amounts["line_total"]),
    )


def _make_manual_line(entry, store, include_tax):
    """The unsaved InvoiceLine of a service: no variant, no stock."""
    quantity = rules.clean_quantity(entry["quantity"])
    price = rules.clean_unit_price(entry["unit_price"])
    amounts = rules.calculate_line_amounts(
        quantity=quantity,
        unit_price=price,
        coupon_discount_amount=entry.get("coupon_discount", 0),
        tax_percent=entry["tax_percent"],
        prices_include_tax=include_tax,
    )
    return InvoiceLine(
        position=entry["number"],
        variant=None,
        seller_store=store,
        product_name=entry["name"],
        unit_name=entry["unit_name"],
        seller_store_name=store.name,
        quantity=quantity,
        unit_price=int(price),
        discount_amount=int(amounts["discount_amount"]),
        coupon_discount_amount=int(entry.get("coupon_discount", 0) or 0),
        tax_percent=amounts["tax_percent"],
        tax_amount=int(amounts["tax_amount"]),
        line_total=int(amounts["line_total"]),
    )


def _check_line_warehouse(kind, store, warehouse):
    """Check the warehouse of one line against the rules of its kind."""
    rules.validate_line_warehouse(
        kind=kind,
        store_id=None if store is None else store.pk,
        warehouse_id=None if warehouse is None else warehouse.pk,
        warehouse_store_id=None if warehouse is None else warehouse.store_id,
        warehouse_is_active=(
            None if warehouse is None else warehouse.is_active
        ),
    )


def _build_lines(*, kind, store, lines, at, prices_include_tax):
    """Check every line; return the unsaved InvoiceLine objects."""
    online = kind == rules.KIND_ONLINE
    entries, errors = _read_lines(
        lines, online, allow_manual=kind == rules.KIND_SALE
    )
    if online:
        sellers = {
            e["seller"].pk for e in entries if e["seller"] is not None
        }
    else:
        sellers = {store.pk}
    catalog = [entry for entry in entries if entry["variant"] is not None]
    variants, products, configs = _load_sources(catalog, sellers)
    barcodes = _load_barcodes({entry["variant"].pk for entry in catalog})
    if online:
        include_tax = bool(prices_include_tax)
    else:
        config = configs.get(store.pk)
        include_tax = config is not None and config.prices_include_tax
    channel = ONLINE if online else IN_STORE
    cache = {}
    rows = []
    for entry in entries:
        seller = entry["seller"] if online else store
        if entry["variant"] is None:
            try:
                rows.append(_make_manual_line(entry, store, include_tax))
            except rules.InvoiceRuleError as exc:
                number = entry["number"]
                errors.append((number, f"ردیف {number}: {exc}"))
            continue
        try:
            variant, store_product = _resolve_product(
                entry, seller, online, variants, products
            )
            percent = _tax_percent(
                store_product, seller, configs, channel, at, cache
            )
            rows.append(
                _make_line(
                    entry, seller, variant, store_product, percent,
                    include_tax,
                    barcode=barcodes.get(variant.pk, ""),
                )
            )
            _check_line_warehouse(kind, store, entry["warehouse"])
        except rules.InvoiceRuleError as exc:
            number = entry["number"]
            errors.append((number, f"ردیف {number}: {exc}"))
    if errors:
        raise ValidationError({"lines": [text for _, text in sorted(errors)]})
    return rows


def _totals(rows, shipping=0):
    goods = sum(row.line_total for row in rows)
    discount = sum(row.discount_amount for row in rows)
    tax = sum(row.tax_amount for row in rows)
    return {
        "subtotal": goods + discount - tax,
        "discount_total": discount,
        "tax_total": tax,
        "shipping_total": shipping,
        "total": goods + shipping,
    }


def _shipping_total(rows, values):
    """Shipping fee in rial: one package per seller store.

    The fee of a seller is kept on his first line.
    """
    packages = {}
    for row in rows:
        package = packages.setdefault(
            row.seller_store_id, {"value": 0, "first": row}
        )
        package["value"] += row.line_total
    thresholds = dict(
        StorePricingSettings.objects.filter(
            store_id__in=list(packages)
        ).values_list("store_id", "free_shipping_threshold_rial")
    )
    total = 0
    for store_id, package in packages.items():
        quote = get_shipping_quote(
            origin_warehouse=None,
            destination_province=values["delivery_province"],
            destination_city=values["delivery_city"],
            shipment_value_rial=package["value"],
            store_threshold_rial=thresholds.get(store_id),
        )
        package["first"].shipping_share = quote.amount_rial
        total += quote.amount_rial
    return total


ONLINE_PRICES_INCLUDE_TAX = True


def preview_online_invoice(*, buyer, receiver, lines, at=None):
    """Price an online order like issue_invoice does, save nothing.

    The lines already have a price, warehouse, discount_amount, coupon_discount_amount,
    and line_total. No number is taken and nothing is written, so one preview
    never waits for another. Returns the unsaved InvoiceLine objects and the totals.
    """
    at = at or timezone.now()
    values = _header_values(
        kind=rules.KIND_ONLINE,
        store=None,
        warehouse=None,
        party=None,
        buyer=buyer,
        receiver=receiver,
        shipping_method="",
        payment_method="",
        prices_include_tax=ONLINE_PRICES_INCLUDE_TAX,
    )
    rows = _build_lines_from_prepared(lines, at)
    coupon_total = sum(getattr(row, "coupon_discount_amount", 0) for row in rows)
    shipping = _shipping_total(rows, values)
    totals = _totals(rows, shipping)
    totals["coupon_discount_total"] = int(coupon_total)
    return rows, totals


def _build_lines_from_prepared(lines, at=None):
    """Convert prepared line dicts to unsaved InvoiceLine objects."""
    at = at or timezone.now()
    # Load all needed data
    variant_ids = {line["variant"].pk for line in lines}
    seller_ids = {line["seller_store"].pk for line in lines}
    variants = ProductVariant.objects.select_related("product__unit").in_bulk(variant_ids)
    from apps.stores.models import Store
    sellers = Store.objects.in_bulk(seller_ids)
    from apps.catalog.models import CatalogProduct
    from apps.pricing.models import StorePricingSettings
    products = {
        (sp.store_id, sp.variant_id): sp
        for sp in StoreProduct.objects.filter(
            store_id__in=seller_ids, variant_id__in=variant_ids
        ).select_related("tax_class")
    }
    configs = {
        cfg.store_id: cfg
        for cfg in StorePricingSettings.objects.filter(store_id__in=seller_ids).select_related("default_tax_class")
    }

    from apps.pricing.taxes.selectors import ONLINE, get_current_tax_rate
    tax_cache = {}

    rows = []
    for line in lines:
        variant = line["variant"]
        unit = variant.product.unit
        allows_decimal = False if unit is None else unit.allows_decimal
        quantity = line["quantity"]
        price = line["unit_price"]
        discount = line.get("discount_amount", 0)
        coupon_discount = line.get("coupon_discount_amount", 0)
        seller = line["seller_store"]
        warehouse = line.get("warehouse")

        # Get tax percent like _build_lines does
        store_product = products.get((seller.pk, variant.pk))
        if store_product and store_product.tax_class:
            tax_class = store_product.tax_class
        elif seller.pk in configs and configs[seller.pk].default_tax_class:
            tax_class = configs[seller.pk].default_tax_class
        else:
            tax_class = None

        if tax_class:
            if tax_class.pk not in tax_cache:
                rate = get_current_tax_rate(tax_class, ONLINE, at)
                tax_cache[tax_class.pk] = Decimal("0") if rate is None else rate
            tax_percent = tax_cache[tax_class.pk]
        else:
            tax_percent = Decimal("0")

        # Calculate line amounts including all discounts and tax
        amounts = rules.calculate_line_amounts(
            quantity=quantity,
            unit_price=price,
            discount_amount=discount,
            coupon_discount_amount=coupon_discount,
            tax_percent=tax_percent,
            prices_include_tax=True,
            allows_decimal=allows_decimal,
        )

        rows.append(InvoiceLine(
            position=0,  # will be set in order
            variant=variant,
            seller_store=seller,
            product_name=variant.product.name,
            variant_name=variant.name,
            sku="",
            barcode=line.get("barcode", ""),
            unit_name="" if unit is None else unit.name,
            seller_store_name="" if seller is None else seller.name,
            warehouse=warehouse,
            warehouse_name="" if warehouse is None else warehouse.name,
            quantity=quantity,
            unit_price=price,
            discount_amount=discount,
            coupon_discount_amount=coupon_discount,
            tax_percent=amounts["tax_percent"],
            tax_amount=int(amounts["tax_amount"]),
            line_total=int(amounts["line_total"]),
        ))
    # Set positions
    for i, row in enumerate(rows, 1):
        row.position = i
    return rows


def issue_invoice(
    *,
    actor,
    kind,
    lines,
    warehouse=None,
    store=None,
    party=None,
    buyer=None,
    receiver=None,
    shipping_method="",
    payment_method="",
    note="",
    issued_at=None,
    prices_include_tax=None,
    charge_shipping=False,
):
    """Create one invoice with its lines in a single transaction.

    No permission check and no stock change here. Any problem raises a
    ValidationError before the number is taken, and a failure later
    rolls the number back together with the invoice.
    """
    if actor is None:
        raise ValueError("actor is required.")
    issued_at = issued_at or timezone.now()
    online = kind == rules.KIND_ONLINE
    if charge_shipping and not online:
        raise ValueError("charge_shipping is only for online invoices.")
    with transaction.atomic():
        values = _header_values(
            kind=kind,
            store=store,
            warehouse=warehouse,
            party=party,
            buyer=buyer,
            receiver=receiver,
            shipping_method=shipping_method,
            payment_method=payment_method,
            prices_include_tax=prices_include_tax,
        )
        note = _clean_note(note)
        rows = _build_lines(
            kind=kind,
            store=store,
            lines=lines,
            at=issued_at,
            prices_include_tax=prices_include_tax,
        )
        shipping = (
            _shipping_total(rows, values) if charge_shipping else 0
        )
        number = next_number(store, kind)
        invoice = Invoice.objects.create(
            kind=kind,
            issuer_type=(
                rules.ISSUER_PLATFORM if online else rules.ISSUER_STORE
            ),
            store=store,
            warehouse=warehouse,
            party=party,
            number=number,
            issued_at=issued_at,
            created_by=actor,
            note=note,
            **values,
            **_totals(rows, shipping),
        )
        for row in rows:
            row.invoice = invoice
        InvoiceLine.objects.bulk_create(rows)
        log_event(
            action=ISSUED,
            actor=actor,
            store=store,
            target=invoice,
            metadata={
                "kind": kind,
                "number": number,
                "line_count": len(rows),
                "total": invoice.total,
                "shipping_total": invoice.shipping_total,
            },
        )
    return invoice


def _check_receivable(invoice):
    if invoice.kind != rules.KIND_PURCHASE or invoice.store_id is None:
        raise _error("invoice", "فقط فاکتور خرید رسید می‌شود.")
    if invoice.status != rules.STATUS_ISSUED:
        raise _error("invoice", "فاکتور باطل‌شده رسید نمی‌شود.")
    if PurchaseReceipt.objects.filter(invoice=invoice).exists():
        raise _error("invoice", "این فاکتور قبلاً رسید شده است.")


def _messages(detail):
    if isinstance(detail, dict):
        detail = [text for texts in detail.values() for text in texts]
    return " ".join(str(text) for text in detail)


def _receive_line(actor, invoice, line):
    try:
        stock_services.apply_movement(
            actor=actor,
            warehouse=invoice.warehouse,
            variant=line.variant,
            owner=invoice.store,
            kind=stock_services.KIND_PURCHASE_IN,
            change=line.quantity,
            reference_type=RECEIPT_REFERENCE_TYPE,
            reference_id=str(invoice.pk),
        )
    except ValidationError as exc:
        text = _messages(exc.detail)
        raise _error("lines", f"ردیف {line.position}: {text}") from exc


def receive_purchase(*, actor, invoice):
    """Receive all the goods of a purchase invoice into its warehouse, once.

    No permission check here. Every line enters the stock of the invoice
    store as a purchase_in movement, without a place. One failing line
    cancels the whole receipt.
    """
    if actor is None:
        raise ValueError("actor is required.")
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
        _check_receivable(locked)
        lines = list(
            locked.lines.select_related("variant")
            .order_by("variant_id", "position")
        )
        for line in lines:
            _receive_line(actor, locked, line)
        receipt = PurchaseReceipt.objects.create(
            invoice=locked, received_by=actor
        )
        log_event(
            action=PURCHASE_RECEIVED,
            actor=actor,
            store=locked.store,
            target=receipt,
            metadata={"invoice": locked.pk, "line_count": len(lines)},
        )
    return receipt
