from django.conf import settings
from django.db import models
from django.db.models import Q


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
                    Q(kind__in=["opening", "transfer_in"], change__gt=0)
                    | Q(kind="transfer_out", change__lt=0)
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