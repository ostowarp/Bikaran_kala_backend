from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from .rules import (
    COPY_CHOICES,
    FOOTER_MAX_LENGTH,
    HEX_COLOR_REGEX,
    INVOICE_PAPER_SIZES,
    RECEIPT_PAPER_SIZES,
    TITLE_MAX_LENGTH,
)


class _SectionSerializer(StrictSerializer):
    """فیلدهای مشترک فاکتور و رسید. همه اختیاری‌اند؛ ننوشته یعنی پیش‌فرض."""

    title = serializers.CharField(max_length=TITLE_MAX_LENGTH, required=False)
    footer_text = serializers.CharField(
        max_length=FOOTER_MAX_LENGTH, required=False, allow_blank=True
    )
    copies = serializers.ListField(
        child=serializers.ChoiceField(choices=COPY_CHOICES),
        allow_empty=False,
        required=False,
    )
    show_logo = serializers.BooleanField(required=False)
    show_stamp = serializers.BooleanField(required=False)
    show_store_name = serializers.BooleanField(required=False)
    show_seller_name = serializers.BooleanField(required=False)
    show_economic_code = serializers.BooleanField(required=False)
    show_postal_code = serializers.BooleanField(required=False)
    show_phone = serializers.BooleanField(required=False)
    show_address = serializers.BooleanField(required=False)
    show_qr_code = serializers.BooleanField(required=False)
    show_barcode = serializers.BooleanField(required=False)
    show_buyer_info = serializers.BooleanField(required=False)
    show_tax = serializers.BooleanField(required=False)
    show_order_note = serializers.BooleanField(required=False)

    def validate_copies(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("هر نسخه فقط یک بار می‌تواند بیاید.")
        return value


class InvoiceSectionSerializer(_SectionSerializer):
    paper_size = serializers.ChoiceField(
        choices=INVOICE_PAPER_SIZES, required=False
    )
    show_line_image = serializers.BooleanField(required=False)
    show_line_barcode = serializers.BooleanField(required=False)
    show_line_sku = serializers.BooleanField(required=False)
    line_color = serializers.RegexField(
        HEX_COLOR_REGEX,
        required=False,
        error_messages={"invalid": "رنگ باید مثل #1A2B3C باشد."},
    )


class ReceiptSectionSerializer(_SectionSerializer):
    paper_size = serializers.ChoiceField(
        choices=RECEIPT_PAPER_SIZES, required=False
    )
    show_cashier_name = serializers.BooleanField(required=False)


class PrintSettingsInputSerializer(StrictSerializer):
    """ورودی PUT. هر بخش و هر کلید ننوشته، پیش‌فرض می‌گیرد."""

    invoice = InvoiceSectionSerializer(required=False)
    receipt = ReceiptSectionSerializer(required=False)