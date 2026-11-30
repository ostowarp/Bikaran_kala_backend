from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.sellers.models import SellerDocument

from .serializers import SellerDocumentSerializer
from .services import REVIEW_STATUSES


class AdminSellerDocumentSerializer(SellerDocumentSerializer):
    """خروجی مدیر پلتفرم: همراه با شناسهٔ فروشنده و بررسی‌کننده."""

    seller_id = serializers.IntegerField(read_only=True)
    reviewed_by_id = serializers.IntegerField(read_only=True)

    class Meta(SellerDocumentSerializer.Meta):
        fields = [
            *SellerDocumentSerializer.Meta.fields,
            "seller_id",
            "reviewed_by_id",
        ]
        read_only_fields = fields


class AdminSellerDocumentReviewSerializer(StrictSerializer):
    status = serializers.ChoiceField(
        choices=list(REVIEW_STATUSES),
        error_messages={
            "required": "وضعیت الزامی است.",
            "invalid_choice": "وضعیت باید approved یا rejected باشد.",
        },
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=SellerDocument._meta.get_field("reject_reason").max_length,
    )