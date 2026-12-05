"""Serializers of the platform admin transfer API."""

from rest_framework import serializers

from apps.catalog.models import ProductVariant
from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import StockTransfer
from apps.inventory.stock.serializers import MAX_ID, _AdminOwnerFilter
from apps.inventory.transfers import rules

from .serializers import (
    StoreTransferCreateSerializer,
    TransferLineInputSerializer,
    _messages,
)

PLATFORM_INTERNAL = "platform_internal"


class AdminTransferQuerySerializer(_AdminOwnerFilter):
    """Filters of the admin list. Every kind is allowed here."""

    status = serializers.ChoiceField(
        choices=StockTransfer.Status.choices,
        required=False,
        error_messages=_messages("وضعیت"),
    )
    kind = serializers.ChoiceField(
        choices=StockTransfer.Kind.choices,
        required=False,
        error_messages=_messages("نوع انتقال"),
    )
    warehouse_id = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("شناسه انبار"),
    )


class AdminLineInputSerializer(TransferLineInputSerializer):
    """A line of a central transfer: any variant, no store is involved."""

    variant_id = serializers.PrimaryKeyRelatedField(
        source="variant",
        queryset=ProductVariant.objects.all(),
        error_messages=_messages("واریانت"),
    )


class AdminTransferCreateSerializer(StoreTransferCreateSerializer):
    """The admin can only create an instant transfer between central warehouses."""

    kind = serializers.ChoiceField(
        choices=[PLATFORM_INTERNAL],
        error_messages=_messages("نوع انتقال"),
    )
    lines = AdminLineInputSerializer(
        many=True,
        allow_empty=False,
        max_length=rules.MAX_LINES,
    )


class AdminTransferRejectSerializer(StrictSerializer):
    reason = serializers.CharField(
        max_length=rules.MAX_TEXT_LENGTH,
        error_messages=_messages("دلیل رد"),
    )