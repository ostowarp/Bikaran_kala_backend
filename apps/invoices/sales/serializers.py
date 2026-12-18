"""Serializers of the sale invoice API."""
from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.invoices import rules
from apps.invoices.models import Invoice
from apps.invoices.purchases.serializers import (
    LIST_FIELDS as PURCHASE_LIST_FIELDS,
    MAX_ID,
    MAX_LINES_MESSAGE,
    NumberField,
    PurchaseInvoiceQuerySerializer,
    PurchaseLineSerializer,
)

LIST_FIELDS = tuple(
    name for name in PURCHASE_LIST_FIELDS if name != "receipt"
)


_GOODS_ONLY = ("discount_amount", "warehouse_id")
_MANUAL_ONLY = ("unit_price", "unit_name", "tax_percent")
_ONE_OF = "دقیقاً یکی از variant_id یا name باید باشد."
_NOT_FOR_MANUAL = "این فیلد در ردیف بدون کالا مجاز نیست."
_ONLY_FOR_MANUAL = "این فیلد فقط در ردیف بدون کالا مجاز است."
_PRICE_REQUIRED = "قیمت واحد ردیف بدون کالا الزامی است."


class SaleLineInputSerializer(StrictSerializer):
    """A goods line (variant_id) or a manual line (name).

    The server prices a goods line, so it has no unit_price. A manual
    line is a service: it has its own unit_price, no discount and no
    warehouse.
    """

    variant_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False
    )
    name = serializers.CharField(
        max_length=rules.MAX_MANUAL_NAME_LENGTH,
        required=False,
        allow_blank=True,
    )
    quantity = NumberField()
    unit_price = NumberField(required=False)
    unit_name = serializers.CharField(
        max_length=rules.MAX_UNIT_NAME_LENGTH,
        required=False,
        allow_blank=True,
    )
    tax_percent = NumberField(required=False)
    discount_amount = NumberField(required=False)
    warehouse_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False, allow_null=True
    )

    def validate(self, attrs):
        manual = "name" in attrs
        if manual == ("variant_id" in attrs):
            raise serializers.ValidationError(_ONE_OF)
        banned = _GOODS_ONLY if manual else _MANUAL_ONLY
        message = _NOT_FOR_MANUAL if manual else _ONLY_FOR_MANUAL
        errors = {key: [message] for key in banned if key in attrs}
        if manual and "unit_price" not in attrs:
            errors["unit_price"] = [_PRICE_REQUIRED]
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class SaleInvoiceCreateSerializer(StrictSerializer):
    party_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False, allow_null=True
    )
    note = serializers.CharField(required=False, allow_blank=True)
    lines = SaleLineInputSerializer(
        many=True,
        max_length=rules.MAX_LINES_PER_INVOICE,
        error_messages={"max_length": MAX_LINES_MESSAGE},
    )


class SaleInvoiceQuerySerializer(PurchaseInvoiceQuerySerializer):
    """Same filters as the purchase list."""


class SaleLineSerializer(PurchaseLineSerializer):
    """Same columns as a purchase line, plus the line warehouse."""

    class Meta(PurchaseLineSerializer.Meta):
        fields = tuple(PurchaseLineSerializer.Meta.fields) + (
            "warehouse_id",
            "warehouse_name",
        )
        read_only_fields = fields


class SaleInvoiceListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = LIST_FIELDS
        read_only_fields = LIST_FIELDS


class SaleInvoiceSerializer(SaleInvoiceListSerializer):
    lines = SaleLineSerializer(many=True, read_only=True)

    class Meta(SaleInvoiceListSerializer.Meta):
        fields = LIST_FIELDS + ("lines",)
        read_only_fields = fields