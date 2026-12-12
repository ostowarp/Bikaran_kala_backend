"""Serializers of the platform identity and print settings."""
from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from ..rules import (
    COPY_CHOICES,
    FOOTER_MAX_LENGTH,
    HEX_COLOR_REGEX,
    INVOICE_PAPER_SIZES,
    MAX_ADDRESS_LENGTH,
    MAX_ECONOMIC_CODE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_POSTAL_CODE_LENGTH,
    TITLE_MAX_LENGTH,
)


class PlatformProfileInputSerializer(StrictSerializer):
    """Input of PUT. Only the name is required."""

    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    address = serializers.CharField(
        max_length=MAX_ADDRESS_LENGTH, required=False, allow_blank=True
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True
    )
    postal_code = serializers.CharField(
        max_length=MAX_POSTAL_CODE_LENGTH, required=False, allow_blank=True
    )
    economic_code = serializers.CharField(
        max_length=MAX_ECONOMIC_CODE_LENGTH,
        required=False,
        allow_blank=True,
    )


class PlatformProfileSerializer(serializers.Serializer):
    """Output of the identity. The logo is not part of it."""

    name = serializers.CharField()
    address = serializers.CharField()
    phone = serializers.CharField()
    postal_code = serializers.CharField()
    economic_code = serializers.CharField()


class PlatformInvoiceSectionSerializer(StrictSerializer):
    """Keys of the online invoice. All are optional: missing = default."""

    title = serializers.CharField(max_length=TITLE_MAX_LENGTH, required=False)
    footer_text = serializers.CharField(
        max_length=FOOTER_MAX_LENGTH, required=False, allow_blank=True
    )
    copies = serializers.ListField(
        child=serializers.ChoiceField(choices=COPY_CHOICES),
        allow_empty=False,
        required=False,
    )
    paper_size = serializers.ChoiceField(
        choices=INVOICE_PAPER_SIZES, required=False
    )
    line_color = serializers.RegexField(
        HEX_COLOR_REGEX,
        required=False,
        error_messages={"invalid": "رنگ باید مثل #1A2B3C باشد."},
    )
    show_logo = serializers.BooleanField(required=False)
    show_economic_code = serializers.BooleanField(required=False)
    show_postal_code = serializers.BooleanField(required=False)
    show_phone = serializers.BooleanField(required=False)
    show_address = serializers.BooleanField(required=False)
    show_qr_code = serializers.BooleanField(required=False)
    show_barcode = serializers.BooleanField(required=False)
    show_buyer_info = serializers.BooleanField(required=False)
    show_seller_store_column = serializers.BooleanField(required=False)
    show_tax = serializers.BooleanField(required=False)
    show_order_note = serializers.BooleanField(required=False)
    show_line_image = serializers.BooleanField(required=False)
    show_line_barcode = serializers.BooleanField(required=False)
    show_line_sku = serializers.BooleanField(required=False)

    def validate_copies(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError(
                "هر نسخه فقط یک بار می‌تواند بیاید."
            )
        return value


class PlatformPrintSettingsInputSerializer(StrictSerializer):
    """Input of PUT. A missing section or key takes its default."""

    invoice = PlatformInvoiceSectionSerializer(required=False)


class PlatformPrintSettingsSerializer(serializers.Serializer):
    """Output of the print settings (for the schema only)."""

    invoice = PlatformInvoiceSectionSerializer()