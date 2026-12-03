from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import Warehouse


class WarehouseSerializer(serializers.ModelSerializer):
    """Read-only output of a warehouse."""

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "name",
            "province",
            "city",
            "address",
            "postal_code",
            "is_active",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


def _text(label, **kwargs):
    # Blank is allowed here on purpose: the service gives the Persian
    # "required" message and checks the length limits.
    return serializers.CharField(
        allow_blank=True,
        error_messages={
            "required": f"{label} الزامی است.",
            "null": f"{label} الزامی است.",
            "invalid": f"{label} معتبر نیست.",
        },
        **kwargs,
    )


class WarehouseCreateSerializer(StrictSerializer):
    name = _text("نام انبار")
    province = _text("استان")
    city = _text("شهر")
    address = _text("آدرس")
    postal_code = _text("کد پستی", required=False, default="")


class WarehouseUpdateSerializer(StrictSerializer):
    name = _text("نام انبار", required=False)
    province = _text("استان", required=False)
    city = _text("شهر", required=False)
    address = _text("آدرس", required=False)
    postal_code = _text("کد پستی", required=False)