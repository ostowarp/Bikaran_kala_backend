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


class SaleLineInputSerializer(StrictSerializer):
    """A sale line has no price; the server prices it."""

    variant_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    quantity = NumberField()
    discount_amount = NumberField(required=False)
    warehouse_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False, allow_null=True
    )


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