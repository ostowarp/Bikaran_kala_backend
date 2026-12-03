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