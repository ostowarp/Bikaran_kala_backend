from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.sellers.models import SellerDocument, SellerDocumentType


class SellerDocumentSerializer(serializers.ModelSerializer):
    """خروجی مدرک؛ نام فایل و بررسی‌کننده عمداً نمی‌آید."""

    class Meta:
        model = SellerDocument
        fields = [
            "id",
            "document_type",
            "status",
            "reject_reason",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SellerDocumentUploadSerializer(StrictSerializer):
    document_type = serializers.ChoiceField(
        choices=SellerDocumentType.choices,
        error_messages={
            "required": "نوع مدرک الزامی است.",
            "invalid_choice": "نوع مدرک معتبر نیست.",
        },
    )
    file = serializers.FileField(
        allow_empty_file=True,
        error_messages={"required": "فایل مدرک الزامی است."},
    )


class SellerDocumentReplaceSerializer(StrictSerializer):
    file = serializers.FileField(
        allow_empty_file=True,
        error_messages={"required": "فایل مدرک الزامی است."},
    )