"""Serializers of the purchase invoice API."""
from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceLine, PurchaseReceipt

MAX_ID = 2**63 - 1
MAX_LINES_MESSAGE = f"فاکتور حداکثر {rules.MAX_LINES_PER_INVOICE} ردیف دارد."


class NumberField(serializers.Field):
    """A number or a numeric text; the invoice rules check the value."""

    default_error_messages = {"invalid": "مقدار باید عدد باشد."}

    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, (int, float, str)):
            self.fail("invalid")
        return data

    def to_representation(self, value):
        return value


class PurchaseLineInputSerializer(StrictSerializer):
    variant_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    quantity = NumberField()
    unit_price = NumberField()
    discount_amount = NumberField(required=False)


class PurchaseInvoiceCreateSerializer(StrictSerializer):
    warehouse_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    party_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False, allow_null=True
    )
    note = serializers.CharField(required=False, allow_blank=True)
    lines = PurchaseLineInputSerializer(
        many=True,
        max_length=rules.MAX_LINES_PER_INVOICE,
        error_messages={"max_length": MAX_LINES_MESSAGE},
    )


class PurchaseInvoiceQuerySerializer(StrictSerializer):
    page = serializers.CharField(required=False, allow_blank=True)
    page_size = serializers.CharField(required=False, allow_blank=True)
    search = serializers.CharField(required=False, allow_blank=True)
    number = serializers.IntegerField(
        min_value=1, max_value=2**31 - 1, required=False
    )
    party_id = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, required=False
    )
    status = serializers.ChoiceField(
        choices=rules.ALL_STATUSES,
        required=False,
        error_messages={
            "invalid_choice": "وضعیت باید issued یا void باشد.",
        },
    )
    issued_from = serializers.DateTimeField(required=False)
    issued_to = serializers.DateTimeField(required=False)


class EmptyBodySerializer(StrictSerializer):
    """The receive request has no fields; any field is refused."""


class PurchaseReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseReceipt
        fields = ("received_at", "received_by_id")
        read_only_fields = fields


class PurchaseLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = (
            "position",
            "variant_id",
            "product_name",
            "variant_name",
            "sku",
            "barcode",
            "unit_name",
            "quantity",
            "unit_price",
            "discount_amount",
            "tax_percent",
            "tax_amount",
            "line_total",
        )
        read_only_fields = fields


LIST_FIELDS = (
    "id",
    "kind",
    "number",
    "status",
    "issued_at",
    "warehouse_id",
    "party_id",
    "issuer_name",
    "counterparty_name",
    "counterparty_phone",
    "subtotal",
    "discount_total",
    "tax_total",
    "total",
    "note",
    "created_at",
    "receipt",
)


class PurchaseInvoiceListSerializer(serializers.ModelSerializer):
    receipt = PurchaseReceiptSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Invoice
        fields = LIST_FIELDS
        read_only_fields = LIST_FIELDS


class PurchaseInvoiceSerializer(PurchaseInvoiceListSerializer):
    lines = PurchaseLineSerializer(many=True, read_only=True)

    class Meta(PurchaseInvoiceListSerializer.Meta):
        fields = LIST_FIELDS + ("lines",)
        read_only_fields = fields