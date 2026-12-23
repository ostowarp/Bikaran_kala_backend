from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.inventory.locations import rules


class Warehouse(models.Model):
    """A place where goods are kept.

    store set   -> the warehouse belongs to that seller's store.
    store empty -> a central warehouse owned by the platform.
    """

    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="warehouses",
        null=True,
        blank=True,
    )
    name = models.CharField("نام انبار", max_length=100)
    province = models.CharField("استان", max_length=100)
    city = models.CharField("شهر", max_length=100)
    address = models.TextField("آدرس")
    postal_code = models.CharField("کد پستی", max_length=10, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    is_default = models.BooleanField("پیش‌فرض", default=False)
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "انبار"
        verbose_name_plural = "انبارها"
        ordering = ["-is_default", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "name"],
                condition=Q(store__isnull=False),
                name="warehouse_unique_name_per_store",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(store__isnull=True),
                name="warehouse_unique_name_central",
            ),
            models.UniqueConstraint(
                fields=["store"],
                condition=Q(is_default=True, store__isnull=False),
                name="warehouse_one_default_per_store",
            ),
            models.UniqueConstraint(
                fields=["is_default"],
                condition=Q(is_default=True, store__isnull=True),
                name="warehouse_one_default_central",
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(is_active=True),
                name="warehouse_default_must_be_active",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_central(self):
        return self.store_id is None


class StockItem(models.Model):
    """How much of one variant lies in one warehouse, for one owner.

    owner set   -> the goods belong to that seller's store.
    owner empty -> the goods belong to the platform itself.
    The owner is stored here and is not read from the warehouse, because a
    seller's goods can lie in a central warehouse of the platform.
    A row is never deleted: movements point to it. Zero means "none left".
    """

    warehouse = models.ForeignKey(
        Warehouse,
        verbose_name="انبار",
        on_delete=models.PROTECT,
        related_name="stock_items",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        verbose_name="واریانت",
        on_delete=models.PROTECT,
        related_name="stock_items",
    )
    owner = models.ForeignKey(
        "stores.Store",
        verbose_name="مالک کالا",
        on_delete=models.PROTECT,
        related_name="owned_stock_items",
        null=True,
        blank=True,
    )
    quantity = models.DecimalField(
        "تعداد", max_digits=12, decimal_places=3, default=0
    )
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "موجودی"
        verbose_name_plural = "موجودی‌ها"
        ordering = ["warehouse_id", "variant_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="stock_item_quantity_non_negative",
            ),
            models.UniqueConstraint(
                fields=["warehouse", "variant", "owner"],
                condition=Q(owner__isnull=False),
                name="stock_item_unique_owned",
            ),
            models.UniqueConstraint(
                fields=["warehouse", "variant"],
                condition=Q(owner__isnull=True),
                name="stock_item_unique_platform",
            ),
        ]

    def __str__(self):
        return f"{self.variant_id} @ {self.warehouse_id}: {self.quantity}"


class StockMovementQuerySet(models.QuerySet):
    """Blocks bulk update and bulk delete, so the ledger stays append-only.

    bulk_update() works through update(), so it is blocked too.
    bulk_create() only adds rows and stays allowed.
    """

    def update(self, *args, **kwargs):
        raise RuntimeError("StockMovement is append-only and cannot be updated.")

    def delete(self):
        raise RuntimeError("StockMovement cannot be deleted.")


class StockMovement(models.Model):
    """One line of the stock ledger. Append-only: no edit, no delete.

    The sum of `change` of one stock item equals its `quantity`.
    The sign of `change` must fit the kind (the database checks it).
    """

    class Kind(models.TextChoices):
        OPENING = "opening", "موجودی اولیه"
        ADJUSTMENT = "adjustment", "اصلاح دستی"
        PLATFORM_ADJUSTMENT = "platform_adjustment", "اصلاح پلتفرم"
        TRANSFER_IN = "transfer_in", "ورود با انتقال"
        TRANSFER_OUT = "transfer_out", "خروج با انتقال"
        COUNT_IN = "count_in", "ورود با انبارگردانی"
        COUNT_OUT = "count_out", "خروج با انبارگردانی"
        PURCHASE_IN = "purchase_in", "ورود با خرید"
        SALE_OUT = "sale_out", "خروج با فروش"
        SALE_RETURN = "sale_return", "برگشت از فروش"

    stock_item = models.ForeignKey(
        StockItem,
        verbose_name="موجودی",
        on_delete=models.PROTECT,
        related_name="movements",
    )
    kind = models.CharField("نوع حرکت", max_length=30, choices=Kind.choices)
    change = models.DecimalField("تغییر", max_digits=12, decimal_places=3)
    quantity_after = models.DecimalField(
        "تعداد پس از حرکت", max_digits=12, decimal_places=3
    )
    reason = models.CharField("دلیل", max_length=200, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    reference_type = models.CharField("نوع ارجاع", max_length=100, blank=True)
    reference_id = models.CharField("شناسه ارجاع", max_length=64, blank=True)
    placement_sources = models.JSONField(
        "محل‌های برداشت", default=dict, blank=True
    )
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True, db_index=True)

    objects = StockMovementQuerySet.as_manager()

    class Meta:
        verbose_name = "حرکت موجودی"
        verbose_name_plural = "حرکت‌های موجودی"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["stock_item", "-created_at"],
                name="stock_move_item_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(change=0),
                name="stock_movement_change_not_zero",
            ),
            models.CheckConstraint(
                condition=Q(quantity_after__gte=0),
                name="stock_movement_after_non_negative",
            ),
            # Meta cannot see Kind, so the values are written as text here.
            models.CheckConstraint(
                condition=(
                    Q(
                        kind__in=[
                            "opening", "transfer_in", "count_in",
                            "purchase_in", "sale_return",
                        ],
                        change__gt=0,
                    )
                    | Q(
                        kind__in=["transfer_out", "count_out", "sale_out"],
                        change__lt=0,
                    )
                    | Q(kind__in=["adjustment", "platform_adjustment"])
                ),
                name="stock_movement_change_matches_kind",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("StockMovement is append-only and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("StockMovement cannot be deleted.")

    def __str__(self):
        return f"{self.kind} {self.change} #{self.pk}"


class StockTransfer(models.Model):
    """Moves goods between two warehouses for one owner.

    seller_internal    -> seller moves own goods between own warehouses (instant).
    platform_internal  -> admin moves goods between central warehouses (instant).
    seller_to_platform -> seller sends goods to a central warehouse (workflow).
    return_to_seller   -> seller requests goods back from central warehouse (workflow).
    """

    class Kind(models.TextChoices):
        SELLER_INTERNAL = "seller_internal", "انتقال داخلی فروشنده"
        PLATFORM_INTERNAL = "platform_internal", "انتقال داخلی پلتفرم"
        SELLER_TO_PLATFORM = "seller_to_platform", "ارسال به انبار مرکزی"
        RETURN_TO_SELLER = "return_to_seller", "برگشت به انبار فروشنده"

    class Status(models.TextChoices):
        REQUESTED = "requested", "درخواست‌شده"
        APPROVED = "approved", "تأییدشده"
        SHIPPED = "shipped", "ارسال‌شده"
        RECEIVED = "received", "دریافت‌شده"
        REJECTED = "rejected", "ردشده"
        CANCELLED = "cancelled", "لغوشده"

    kind = models.CharField("نوع انتقال", max_length=30, choices=Kind.choices)
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=Status.choices,
        default=Status.REQUESTED,
        db_index=True,
    )
    from_warehouse = models.ForeignKey(
        Warehouse,
        verbose_name="انبار مبدأ",
        on_delete=models.PROTECT,
        related_name="outgoing_transfers",
    )
    to_warehouse = models.ForeignKey(
        Warehouse,
        verbose_name="انبار مقصد",
        on_delete=models.PROTECT,
        related_name="incoming_transfers",
    )
    owner = models.ForeignKey(
        "stores.Store",
        verbose_name="مالک کالا",
        on_delete=models.PROTECT,
        related_name="stock_transfers",
        null=True,
        blank=True,
    )
    note = models.CharField("یادداشت", max_length=200, blank=True)
    rejection_reason = models.CharField("دلیل رد", max_length=200, blank=True)
    discrepancy_note = models.CharField("یادداشت اختلاف", max_length=200, blank=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="درخواست‌دهنده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="تأییدکننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ردکننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="لغوکننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    shipped_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ارسال‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دریافت‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    approved_at = models.DateTimeField("زمان تأیید", null=True, blank=True)
    rejected_at = models.DateTimeField("زمان رد", null=True, blank=True)
    cancelled_at = models.DateTimeField("زمان لغو", null=True, blank=True)
    shipped_at = models.DateTimeField("زمان ارسال", null=True, blank=True)
    received_at = models.DateTimeField("زمان دریافت", null=True, blank=True)
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "انتقال موجودی"
        verbose_name_plural = "انتقال‌های موجودی"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["owner", "-created_at"],
                name="stk_tr_owner_created_idx",
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="stk_tr_status_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(from_warehouse=F("to_warehouse")),
                name="stock_transfer_distinct_warehouses",
            ),
            # Meta cannot see Kind or Status, so values are written as text.
            models.CheckConstraint(
                condition=Q(kind="platform_internal") | Q(owner__isnull=False),
                name="stock_transfer_owner_required_unless_platform",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(kind__in=["seller_internal", "platform_internal"])
                    | Q(status="received")
                ),
                name="stock_transfer_instant_must_be_received",
            ),
            models.CheckConstraint(
                condition=~Q(status="rejected") | ~Q(rejection_reason=""),
                name="stock_transfer_rejected_needs_reason",
            ),
        ]

    def __str__(self):
        return f"{self.kind} ({self.status}) #{self.pk}"


class StockTransferLine(models.Model):
    """One variant line inside a StockTransfer.

    quantity_sent is filled on ship. quantity_received is filled on receive
    and may be 0 when the whole line is missing; discrepancy is computed.
    """

    transfer = models.ForeignKey(
        StockTransfer,
        verbose_name="انتقال",
        on_delete=models.PROTECT,
        related_name="lines",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        verbose_name="واریانت",
        on_delete=models.PROTECT,
        related_name="transfer_lines",
    )
    quantity_requested = models.DecimalField(
        "تعداد درخواستی", max_digits=12, decimal_places=3
    )
    quantity_sent = models.DecimalField(
        "تعداد ارسالی", max_digits=12, decimal_places=3, null=True, blank=True
    )
    quantity_received = models.DecimalField(
        "تعداد دریافتی", max_digits=12, decimal_places=3, null=True, blank=True
    )

    class Meta:
        verbose_name = "ردیف انتقال"
        verbose_name_plural = "ردیف‌های انتقال"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["transfer", "variant"],
                name="transfer_line_unique_variant",
            ),
            models.CheckConstraint(
                condition=Q(quantity_requested__gt=0),
                name="transfer_line_requested_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(quantity_sent__isnull=True)
                    | (
                        Q(quantity_sent__gt=0)
                        & Q(quantity_sent__lte=F("quantity_requested"))
                    )
                ),
                name="transfer_line_sent_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(quantity_received__isnull=True)
                    | (
                        Q(quantity_sent__isnull=False)
                        & Q(quantity_received__gte=0)
                        & Q(quantity_received__lte=F("quantity_sent"))
                    )
                ),
                name="transfer_line_received_valid",
            ),
        ]

    @property
    def discrepancy(self):
        if self.quantity_sent is None or self.quantity_received is None:
            return None
        return self.quantity_sent - self.quantity_received

    def __str__(self):
        return f"transfer #{self.transfer_id}: {self.variant_id} x {self.quantity_requested}"


class Stocktake(models.Model):
    """A physical count of one warehouse, applied to the ledger when approved.

    full    -> every stock row of the warehouse is copied in when it starts.
    partial -> only the chosen variants are counted.
    The ledger changes only on apply: one movement per line that differs.
    """

    class Kind(models.TextChoices):
        FULL = "full", "کامل"
        PARTIAL = "partial", "جزئی"

    class Status(models.TextChoices):
        COUNTING = "counting", "در حال شمارش"
        SUBMITTED = "submitted", "ارسال‌شده برای تأیید"
        APPLIED = "applied", "اعمال‌شده"
        REJECTED = "rejected", "ردشده"
        CANCELLED = "cancelled", "لغوشده"

    warehouse = models.ForeignKey(
        Warehouse,
        verbose_name="انبار",
        on_delete=models.PROTECT,
        related_name="stocktakes",
    )
    kind = models.CharField("نوع شمارش", max_length=20, choices=Kind.choices)
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=Status.choices,
        default=Status.COUNTING,
        db_index=True,
    )
    note = models.CharField("یادداشت", max_length=200, blank=True)
    rejection_reason = models.CharField("دلیل رد", max_length=200, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ایجادکننده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ارسال‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    applied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="اعمال‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ردکننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="لغوکننده",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    submitted_at = models.DateTimeField("زمان ارسال", null=True, blank=True)
    applied_at = models.DateTimeField("زمان اعمال", null=True, blank=True)
    rejected_at = models.DateTimeField("زمان رد", null=True, blank=True)
    cancelled_at = models.DateTimeField("زمان لغو", null=True, blank=True)
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "انبارگردانی"
        verbose_name_plural = "انبارگردانی‌ها"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["warehouse", "-created_at"],
                name="stk_take_wh_created_idx",
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="stk_take_status_created_idx",
            ),
        ]
        constraints = [
            # Meta cannot see Status, so the value is written as text.
            models.CheckConstraint(
                condition=~Q(status="rejected") | ~Q(rejection_reason=""),
                name="stocktake_rejected_needs_reason",
            ),
        ]

    def __str__(self):
        return f"{self.kind} ({self.status}) #{self.pk}"


class StocktakeLine(models.Model):
    """One variant (of one owner) inside a Stocktake.

    expected_quantity and expected_last_movement are a snapshot taken when
    the line is created. On apply they show whether the stock moved meanwhile.
    counted_quantity stays empty until the line is counted; 0 is a real count.
    """

    stocktake = models.ForeignKey(
        Stocktake,
        verbose_name="انبارگردانی",
        on_delete=models.PROTECT,
        related_name="lines",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        verbose_name="واریانت",
        on_delete=models.PROTECT,
        related_name="stocktake_lines",
    )
    owner = models.ForeignKey(
        "stores.Store",
        verbose_name="مالک کالا",
        on_delete=models.PROTECT,
        related_name="stocktake_lines",
        null=True,
        blank=True,
    )
    expected_quantity = models.DecimalField(
        "موجودی سیستم", max_digits=12, decimal_places=3
    )
    expected_last_movement = models.ForeignKey(
        StockMovement,
        verbose_name="آخرین حرکت هنگام شروع",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    counted_quantity = models.DecimalField(
        "تعداد شمارش‌شده",
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
    )
    note = models.CharField("یادداشت", max_length=200, blank=True)

    class Meta:
        verbose_name = "ردیف انبارگردانی"
        verbose_name_plural = "ردیف‌های انبارگردانی"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["stocktake", "variant", "owner"],
                condition=Q(owner__isnull=False),
                name="stocktake_line_unique_owned",
            ),
            models.UniqueConstraint(
                fields=["stocktake", "variant"],
                condition=Q(owner__isnull=True),
                name="stocktake_line_unique_platform",
            ),
            models.CheckConstraint(
                condition=Q(expected_quantity__gte=0),
                name="stocktake_line_expected_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(counted_quantity__isnull=True)
                | Q(counted_quantity__gte=0),
                name="stocktake_line_counted_non_negative",
            ),
        ]

    @property
    def discrepancy(self):
        if self.counted_quantity is None:
            return None
        return self.counted_quantity - self.expected_quantity

    def __str__(self):
        return f"stocktake #{self.stocktake_id}: {self.variant_id}"


class WarehouseLocation(models.Model):
    """A named spot inside one warehouse, such as shelf A-03-2-B.

    code is stored as the user wrote it (trimmed, upper case).
    code_key is the same code without leading zeros in numeric parts, so
    A-03 and A-3 are the same spot. It is used for uniqueness and search.
    Both are built in save() when the row is created. code never changes
    afterwards; the service layer enforces that rule.
    """

    warehouse = models.ForeignKey(
        Warehouse,
        verbose_name="انبار",
        on_delete=models.PROTECT,
        related_name="locations",
    )
    code = models.CharField("کد محل", max_length=32)
    code_key = models.CharField("کلید کد", max_length=32, editable=False)
    name = models.CharField("نام", max_length=100, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "محل در انبار"
        verbose_name_plural = "محل‌های انبار"
        ordering = ["warehouse_id", "code", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "code_key"],
                name="warehouse_location_unique_key",
            ),
            models.CheckConstraint(
                condition=~Q(code_key=""),
                name="warehouse_location_key_not_empty",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.code = rules.clean_code(self.code)
            self.code_key = rules.make_code_key(self.code)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.code


class StockPlacement(models.Model):
    """How many units of one stock row lie in one location.

    The location must belong to the same warehouse as the stock row.
    The sum of the placements of a stock row never exceeds its quantity;
    the rest is "without location". A database rule cannot see across
    tables, so the service layer enforces both rules under a lock.
    A row with zero quantity is deleted. The movement ledger is not
    touched, because the total quantity does not change.
    """

    stock_item = models.ForeignKey(
        StockItem,
        verbose_name="موجودی",
        on_delete=models.PROTECT,
        related_name="placements",
    )
    location = models.ForeignKey(
        WarehouseLocation,
        verbose_name="محل",
        on_delete=models.PROTECT,
        related_name="placements",
    )
    quantity = models.DecimalField(
        "تعداد", max_digits=12, decimal_places=3
    )
    created_at = models.DateTimeField("زمان ساخت", auto_now_add=True)
    updated_at = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        verbose_name = "جایگیری موجودی"
        verbose_name_plural = "جایگیری‌های موجودی"
        ordering = ["stock_item_id", "location_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="stock_placement_quantity_positive",
            ),
            models.UniqueConstraint(
                fields=["stock_item", "location"],
                name="stock_placement_unique_location",
            ),
        ]

    def __str__(self):
        return f"{self.stock_item_id} @ {self.location_id}: {self.quantity}"