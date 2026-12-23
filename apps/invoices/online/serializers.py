"""Serializers of the online checkout API."""
from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.invoices import rules
from apps.invoices.models import InvoiceLine
from apps.invoices.purchases.serializers import (
    MAX_ID,
    MAX_LINES_MESSAGE,
    NumberField,
)

_NO_LINES = "سبد خرید خالی است."


class CheckoutLineInputSerializer(StrictSerializer):
    """One wanted row. The price is never taken from the buyer."""

    variant_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    seller_store_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID
    )
    quantity = NumberField()


class ReceiverInputSerializer(StrictSerializer):
    """Who gets the goods. Only the postal code may be empty."""

    name = serializers.CharField(max_length=rules.MAX_NAME_LENGTH)
    phone = serializers.CharField(max_length=rules.MAX_PHONE_LENGTH)
    province = serializers.CharField(
        max_length=rules.MAX_PROVINCE_CITY_LENGTH
    )
    city = serializers.CharField(max_length=rules.MAX_PROVINCE_CITY_LENGTH)
    address = serializers.CharField(max_length=rules.MAX_ADDRESS_LENGTH)
    postal_code = serializers.CharField(
        max_length=rules.MAX_POSTAL_CODE_LENGTH,
        allow_blank=True,
        default="",
    )


class CheckoutPreviewInputSerializer(StrictSerializer):
    receiver = ReceiverInputSerializer()
    lines = CheckoutLineInputSerializer(
        many=True,
        allow_empty=False,
        max_length=rules.MAX_LINES_PER_INVOICE,
        error_messages={
            "empty": _NO_LINES,
            "max_length": MAX_LINES_MESSAGE,
        },
    )


class CheckoutLineSerializer(serializers.ModelSerializer):
    """A priced row for the buyer; the warehouse is not shown."""

    class Meta:
        model = InvoiceLine
        fields = (
            "variant_id",
            "seller_store_id",
            "product_name",
            "variant_name",
            "seller_store_name",
            "quantity",
            "unit_price",
            "discount_amount",
            "tax_percent",
            "tax_amount",
            "line_total",
        )
        read_only_fields = fields


class CheckoutTotalsSerializer(serializers.Serializer):
    subtotal = serializers.IntegerField()
    discount_total = serializers.IntegerField()
    tax_total = serializers.IntegerField()
    shipping_total = serializers.IntegerField()
    total = serializers.IntegerField()


class CheckoutPreviewSerializer(serializers.Serializer):
    lines = CheckoutLineSerializer(many=True)
    totals = CheckoutTotalsSerializer()