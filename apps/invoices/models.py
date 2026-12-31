"""Invoices of stores and of the platform (purchase, sale, POS, online)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from . import rules


class InvoiceQuerySet(models.QuerySet):
    """Blocks bulk delete: an invoice is voided, it is never deleted."""

    def delete(self):
        raise RuntimeError("Invoice cannot be deleted.")


class Invoice(models.Model):
    """One invoice of a store or of the platform.

    The text columns (issuer, counterparty, delivery) are a frozen copy,
    so later edits of a store or a customer never change an old invoice.
    Money is whole rials. The amounts follow this rule:
        total = subtotal - discount_total + tax_total + shipping_total
    store kinds -> issued by one store, with the identity of that store.
    online kind -> issued in the name of the platform, with no store.
    """

    class Kind(models.TextChoices):
        PURCHASE = rules.KIND_PURCHASE, "خرید"
        SALE = rules.KIND_SALE, "فروش حضوری"
        POS = rules.KIND_POS, "فروش صندوق"
        ONLINE = rules.KIND_ONLINE, "سفارش آنلاین"

    class IssuerType(models.TextChoices):
        STORE = rules.ISSUER_STORE, "فروشگاه"
        PLATFORM = rules.ISSUER_PLATFORM, "پلتفرم"

    class Status(models.TextChoices):
        ISSUED = rules.STATUS_ISSUED, "صادر شده"
        VOID = rules.STATUS_VOID, "باطل شده"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    issuer_type = models.CharField(
        max_length=20, choices=IssuerType.choices
    )
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="invoices",
        null=True,
        blank=True,
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="invoices",
        null=True,
        blank=True,
    )
    party = models.ForeignKey(
        "parties.Party",
        on_delete=models.PROTECT,
        related_name="invoices",
        null=True,
        blank=True,
    )
    number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ISSUED
    )
    issued_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )

    # Frozen copy of the issuer.
    issuer_name = models.CharField(max_length=rules.MAX_NAME_LENGTH)
    issuer_address = models.TextField(blank=True)
    issuer_phone = models.CharField(
        max_length=rules.MAX_PHONE_LENGTH, blank=True
    )
    issuer_postal_code = models.CharField(
        max_length=rules.MAX_POSTAL_CODE_LENGTH, blank=True
    )
    issuer_economic_code = models.CharField(
        max_length=rules.MAX_ECONOMIC_CODE_LENGTH, blank=True
    )

    # Frozen copy of the other side (customer, supplier or receiver).
    # On online invoices this is the receiver of the delivery.
    counterparty_name = models.CharField(
        max_length=rules.MAX_NAME_LENGTH, blank=True
    )
    counterparty_phone = models.CharField(
        max_length=rules.MAX_PHONE_LENGTH, blank=True
    )

    # Online invoices only.
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="online_invoices",
        null=True,
        blank=True,
    )
    # Frozen copy of the buyer name (online only, from the account).
    buyer_name = models.CharField(
        max_length=rules.MAX_BUYER_NAME_LENGTH, blank=True
    )
    buyer_phone = models.CharField(
        max_length=rules.MAX_PHONE_LENGTH, blank=True
    )
    # Labels only: payment and shipment details live elsewhere.
    shipping_method = models.CharField(
        max_length=rules.MAX_METHOD_LENGTH, blank=True
    )
    payment_method = models.CharField(
        max_length=rules.MAX_METHOD_LENGTH, blank=True
    )
    delivery_province = models.CharField(
        max_length=rules.MAX_PROVINCE_CITY_LENGTH, blank=True
    )
    delivery_city = models.CharField(
        max_length=rules.MAX_PROVINCE_CITY_LENGTH, blank=True
    )
    delivery_address = models.TextField(blank=True)
    delivery_postal_code = models.CharField(
        max_length=rules.MAX_POSTAL_CODE_LENGTH, blank=True
    )

    subtotal = models.BigIntegerField(default=0)
    discount_total = models.BigIntegerField(default=0)
    tax_total = models.BigIntegerField(default=0)
    # Shipping fee in rial: only an online invoice has it.
    shipping_total = models.BigIntegerField(default=0)
    total = models.BigIntegerField(default=0)
    # Rial already given back for lines cancelled one by one.
    refunded_total = models.BigIntegerField(default=0)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = InvoiceQuerySet.as_manager()

    class Meta:
        verbose_name = "فاکتور"
        verbose_name_plural = "فاکتورها"
        ordering = ["-issued_at", "-id"]
        indexes = [
            models.Index(
                fields=["store", "kind", "-issued_at"],
                name="invoice_store_kind_issued_idx",
            ),
            models.Index(
                fields=["kind", "-issued_at"],
                name="invoice_kind_issued_idx",
            ),
            models.Index(
                fields=["buyer", "-issued_at"],
                name="invoice_buyer_issued_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=list(rules.ALL_KINDS)),
                name="invoice_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=list(rules.ALL_STATUSES)),
                name="invoice_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        kind=rules.KIND_ONLINE,
                        issuer_type=rules.ISSUER_PLATFORM,
                        store__isnull=True,
                    )
                    | (
                        ~Q(kind=rules.KIND_ONLINE)
                        & Q(
                            issuer_type=rules.ISSUER_STORE,
                            store__isnull=False,
                        )
                    )
                ),
                name="invoice_issuer_matches_kind",
            ),
            models.CheckConstraint(
                condition=(
                    Q(party__isnull=True)
                    | Q(kind__in=[rules.KIND_PURCHASE, rules.KIND_SALE])
                ),
                name="invoice_party_only_purchase_sale",
            ),
            models.CheckConstraint(
                condition=(
                    Q(buyer__isnull=True) | Q(kind=rules.KIND_ONLINE)
                ),
                name="invoice_buyer_only_online",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(kind=rules.KIND_ONLINE) | Q(buyer__isnull=False)
                ),
                name="invoice_online_requires_buyer",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=rules.KIND_ONLINE)
                    | Q(
                        buyer_name="",
                        buyer_phone="",
                        shipping_method="",
                        payment_method="",
                    )
                ),
                name="invoice_online_fields_only_online",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(kind=rules.KIND_ONLINE)
                    | (
                        ~Q(counterparty_name="")
                        & ~Q(counterparty_phone="")
                        & ~Q(delivery_province="")
                        & ~Q(delivery_city="")
                        & ~Q(delivery_address="")
                    )
                ),
                name="invoice_online_requires_receiver",
            ),
            models.CheckConstraint(
                condition=Q(number__gte=1),
                name="invoice_number_positive",
            ),
            models.UniqueConstraint(
                fields=["store", "kind", "number"],
                condition=Q(store__isnull=False),
                name="invoice_store_kind_number_uniq",
            ),
            models.UniqueConstraint(
                fields=["number"],
                condition=Q(store__isnull=True),
                name="invoice_platform_number_uniq",
            ),
            models.CheckConstraint(
                condition=Q(
                    subtotal__gte=0,
                    discount_total__gte=0,
                    tax_total__gte=0,
                    shipping_total__gte=0,
                    total__gte=0,
                ),
                name="invoice_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=rules.KIND_ONLINE) | Q(shipping_total=0)
                ),
                name="invoice_shipping_only_online",
            ),
            models.CheckConstraint(
                condition=Q(
                    total=F("subtotal")
                    - F("discount_total")
                    + F("tax_total")
                    + F("shipping_total")
                ),
                name="invoice_total_matches_parts",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(kind=rules.KIND_PURCHASE)
                    | Q(warehouse__isnull=False)
                ),
                name="invoice_purchase_requires_warehouse",
            ),
            models.CheckConstraint(
                condition=Q(
                    refunded_total__gte=0, refunded_total__lte=F("total")
                ),
                name="invoice_refunded_within_total",
            ),
        ]

    def delete(self, *args, **kwargs):
        raise RuntimeError("Invoice cannot be deleted.")

    def __str__(self):
        return f"{self.kind} #{self.number}"


class InvoiceLineQuerySet(models.QuerySet):
    """Blocks bulk update and bulk delete: lines are append-only.

    bulk_update() works through update(), so it is blocked too.
    bulk_create() only adds rows and stays allowed.
    """

    def update(self, *args, **kwargs):
        raise RuntimeError("InvoiceLine cannot be updated.")

    def delete(self):
        raise RuntimeError("InvoiceLine cannot be deleted.")


class InvoiceLine(models.Model):
    """One row of an invoice. Append-only: no edit, no delete.

    The names and the sku are a frozen copy. The seller store is kept as
    a link and as a name. The name or the phone of the seller person is
    never stored. A correction is made by voiding the invoice.

    A manual line (a service) has no variant and no warehouse: its
    product_name is the name the seller typed, and it never moves stock.
    """

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    position = models.PositiveIntegerField()
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.PROTECT,
        related_name="invoice_lines",
        null=True,
        blank=True,
    )
    seller_store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="sold_invoice_lines",
        null=True,
        blank=True,
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="invoice_lines",
        null=True,
        blank=True,
    )
    product_name = models.CharField(max_length=255)
    variant_name = models.CharField(max_length=255, blank=True)
    sku = models.CharField(max_length=64, blank=True)
    barcode = models.CharField(max_length=14, blank=True)
    unit_name = models.CharField(max_length=100, blank=True)
    seller_store_name = models.CharField(
        max_length=rules.MAX_NAME_LENGTH, blank=True
    )
    warehouse_name = models.CharField(max_length=100, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.BigIntegerField()
    discount_amount = models.BigIntegerField(default=0)
    coupon_discount_amount = models.BigIntegerField(default=0)
    tax_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )
    tax_amount = models.BigIntegerField(default=0)
    line_total = models.BigIntegerField()
    # The fee of the seller package, only on his first online line.
    shipping_share = models.BigIntegerField(default=0)

    objects = InvoiceLineQuerySet.as_manager()

    class Meta:
        verbose_name = "ردیف فاکتور"
        verbose_name_plural = "ردیف‌های فاکتور"
        ordering = ["invoice_id", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "position"],
                name="invoice_line_position_uniq",
            ),
            models.CheckConstraint(
                condition=Q(position__gte=1),
                name="invoice_line_position_positive",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="invoice_line_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(
                    unit_price__gte=0,
                    discount_amount__gte=0,
                    tax_amount__gte=0,
                    line_total__gte=0,
                ),
                name="invoice_line_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(shipping_share__gte=0),
                name="invoice_line_shipping_share_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(tax_percent__gte=0, tax_percent__lte=100),
                name="invoice_line_tax_percent_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(variant__isnull=False) | ~Q(product_name="")
                ),
                name="invoice_line_manual_has_name",
            ),
            models.CheckConstraint(
                condition=(
                    Q(variant__isnull=False) | Q(warehouse__isnull=True)
                ),
                name="invoice_line_manual_no_warehouse",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("InvoiceLine cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("InvoiceLine cannot be deleted.")

    def __str__(self):
        return f"{self.invoice_id}/{self.position}"


class InvoiceLineCancel(models.Model):
    """The cancel of one line of an online order. Append-only.

    It says which store took the line back, who did it and how many
    rial went back to the buyer. A line has at most one cancel.
    """

    line = models.OneToOneField(
        InvoiceLine,
        on_delete=models.PROTECT,
        related_name="cancel",
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="line_cancels",
    )
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="+",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    amount = models.BigIntegerField()
    cancelled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="invoice_line_cancel_amount_non_negative",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("InvoiceLineCancel cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("InvoiceLineCancel cannot be deleted.")

    def __str__(self):
        return f"{self.invoice_id}/{self.line_id}"


class InvoiceCounter(models.Model):
    """Last number used. One row per (store, kind); one for the platform.

    The service locks the row with select_for_update inside the
    transaction that issues the invoice, so a failed issue gives the
    number back.
    """

    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="invoice_counters",
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=20, choices=Invoice.Kind.choices)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "شمارندهٔ فاکتور"
        verbose_name_plural = "شمارنده‌های فاکتور"
        constraints = [
            models.UniqueConstraint(
                fields=["store", "kind"],
                condition=Q(store__isnull=False),
                name="invoice_counter_store_kind_uniq",
            ),
            models.UniqueConstraint(
                fields=["kind"],
                condition=Q(store__isnull=True),
                name="invoice_counter_platform_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    Q(store__isnull=True, kind=rules.KIND_ONLINE)
                    | (
                        Q(store__isnull=False)
                        & ~Q(kind=rules.KIND_ONLINE)
                    )
                ),
                name="invoice_counter_scope_matches_kind",
            ),
        ]

    def __str__(self):
        return f"{self.store_id}/{self.kind}: {self.last_number}"


class PlatformProfile(models.Model):
    """The identity and print settings of the platform. Only one row.

    Until the first save there is no row and the defaults are returned,
    like StorePrintSettings. Online invoices show only the platform: the
    address, phone or name of a seller is never printed there.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    name = models.CharField(max_length=rules.MAX_NAME_LENGTH)
    address = models.TextField(blank=True)
    phone = models.CharField(
        max_length=rules.MAX_PHONE_LENGTH, blank=True
    )
    postal_code = models.CharField(
        max_length=rules.MAX_POSTAL_CODE_LENGTH, blank=True
    )
    economic_code = models.CharField(
        max_length=rules.MAX_ECONOMIC_CODE_LENGTH, blank=True
    )
    logo = models.ImageField(upload_to="platform/logo/", blank=True)
    print_config = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "مشخصات پلتفرم"
        verbose_name_plural = "مشخصات پلتفرم"
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1),
                name="platform_profile_single_row",
            ),
        ]

    def __str__(self):
        return self.name


class PurchaseReceiptQuerySet(models.QuerySet):
    """Blocks bulk update and bulk delete: receipts are append-only."""

    def update(self, *args, **kwargs):
        raise RuntimeError("PurchaseReceipt cannot be updated.")

    def delete(self):
        raise RuntimeError("PurchaseReceipt cannot be deleted.")


class PurchaseReceipt(models.Model):
    """Proof that the goods of a purchase invoice entered stock.

    One row per invoice: the unique link stops a second receipt.
    The stock movements point back to the invoice with
    reference_type and reference_id. Append-only: no edit, no delete.
    The database cannot see the kind of the invoice, so the service
    checks that it is a purchase.
    """

    invoice = models.OneToOneField(
        Invoice,
        on_delete=models.PROTECT,
        related_name="receipt",
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    received_at = models.DateTimeField(auto_now_add=True)

    objects = PurchaseReceiptQuerySet.as_manager()

    class Meta:
        verbose_name = "رسید کالای خرید"
        verbose_name_plural = "رسیدهای کالای خرید"
        ordering = ["-received_at", "-id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("PurchaseReceipt cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("PurchaseReceipt cannot be deleted.")

    def __str__(self):
        return f"receipt of invoice {self.invoice_id}"


class OnlineOrderKey(models.Model):
    """The Idempotency-Key of one placed online order. Append-only.

    One buyer and one key give one order, so a repeated request gets
    the first order back. request_hash is the sha256 of the request
    and tells a repeat from another order with the same key.
    """

    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    key = models.CharField(max_length=64)
    request_hash = models.CharField(max_length=64)
    invoice = models.OneToOneField(
        Invoice,
        on_delete=models.PROTECT,
        related_name="order_key",
    )
    payment_reference = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["buyer", "key"],
                name="online_order_key_unique_per_buyer",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("OnlineOrderKey cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("OnlineOrderKey cannot be deleted.")

    def __str__(self):
        return f"{self.buyer_id}/{self.key}"
