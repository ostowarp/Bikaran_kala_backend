"""Serializers of the stocktake API."""

from rest_framework import serializers

from apps.catalog.models import ProductVariant
from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import Stocktake, StocktakeLine, Warehouse
from apps.inventory.stock.serializers import (
    MAX_ID,
    StockUnitSerializer,
    StockVariantSerializer,
    StockWarehouseSerializer,
)
from apps.inventory.stocktakes import rules
from apps.inventory.transfers.rules import MAX_TEXT_LENGTH
from apps.inventory.transfers.serializers import StoreVariantField
from apps.stores.models import Store


def _messages(label):
    return {
        "required": f"{label} الزامی است.",
        "null": f"{label} الزامی است.",
        "blank": f"{label} الزامی است.",
        "invalid": f"{label} معتبر نیست.",
        "min_value": f"{label} معتبر نیست.",
        "max_value": f"{label} معتبر نیست.",
        "invalid_choice": f"{label} معتبر نیست.",
        "incorrect_type": f"{label} معتبر نیست.",
        "does_not_exist": f"{label} پیدا نشد.",
        "max_length": f"{label} بیش از حد مجاز طولانی است.",
    }


# ----------------------------------------------------------------- query


class StocktakeQuerySerializer(serializers.Serializer):
    """Filters of a stocktake list. Unknown query keys (page, ...) are ignored."""

    status = serializers.ChoiceField(
        choices=Stocktake.Status.choices,
        required=False,
        error_messages=_messages("وضعیت"),
    )
    kind = serializers.ChoiceField(
        choices=Stocktake.Kind.choices,
        required=False,
        error_messages=_messages("نوع انبارگردانی"),
    )
    warehouse_id = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("شناسه انبار"),
    )


class AdminStocktakeQuerySerializer(StocktakeQuerySerializer):
    """Filters for stocktakes across platform warehouses."""

    store_id = serializers.PrimaryKeyRelatedField(
        source="store",
        queryset=Store.objects.all(),
        required=False,
        error_messages=_messages("فروشگاه"),
    )
    central = serializers.BooleanField(
        required=False,
        error_messages=_messages("انبار مرکزی"),
    )

    def validate(self, attrs):
        if attrs.get("store") is not None and attrs.get("central"):
            raise serializers.ValidationError(
                {"store_id": ["فیلتر فروشگاه و انبار مرکزی را نمی‌توان با هم داد."]}
            )
        return attrs


class StocktakeLineQuerySerializer(serializers.Serializer):
    """Filters of the lines of one stocktake."""

    only_uncounted = serializers.BooleanField(
        required=False, error_messages=_messages("فیلتر شمارش‌نشده‌ها")
    )
    only_discrepancy = serializers.BooleanField(
        required=False, error_messages=_messages("فیلتر اختلاف‌ها")
    )

    def validate(self, attrs):
        if attrs.get("only_uncounted") and attrs.get("only_discrepancy"):
            raise serializers.ValidationError(
                {"only_discrepancy": ["این دو فیلتر را نمی‌توان هم‌زمان به کار برد."]}
            )
        return attrs


# ----------------------------------------------------------------- input


class StocktakeLineInputSerializer(StrictSerializer):
    """One line of a partial stocktake: only which variant to count."""

    variant_id = StoreVariantField(
        source="variant",
        error_messages=_messages("واریانت"),
    )


class StocktakeCreateSerializer(StrictSerializer):
    """Body of a new stocktake. The counting rules live in the service."""

    warehouse_id = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("انبار"),
    )
    kind = serializers.ChoiceField(
        choices=Stocktake.Kind.choices,
        error_messages=_messages("نوع انبارگردانی"),
    )
    lines = StocktakeLineInputSerializer(
        many=True,
        required=False,
        max_length=rules.MAX_PARTIAL_LINES,
        error_messages={
            "not_a_list": "ردیف‌ها معتبر نیست.",
            "null": "ردیف‌ها معتبر نیست.",
            "max_length": "تعداد ردیف‌ها بیش از حد مجاز است.",
        },
    )
    note = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=MAX_TEXT_LENGTH,
        error_messages=_messages("یادداشت"),
    )


class AdminStocktakeLineInputSerializer(StrictSerializer):
    """One line of a partial stocktake. An empty owner is set by the view."""

    variant_id = serializers.PrimaryKeyRelatedField(
        source="variant",
        queryset=ProductVariant.objects.all(),
        error_messages=_messages("واریانت"),
    )
    owner_store_id = serializers.PrimaryKeyRelatedField(
        source="owner_store",
        queryset=Store.objects.all(),
        allow_null=True,
        default=None,
        error_messages=_messages("فروشگاه مالک"),
    )


class AdminStocktakeCreateSerializer(StocktakeCreateSerializer):
    """Platform body: any warehouse, and each line may name its owner."""

    warehouse_id = serializers.PrimaryKeyRelatedField(
        source="warehouse",
        queryset=Warehouse.objects.all(),
        error_messages=_messages("انبار"),
    )
    lines = AdminStocktakeLineInputSerializer(
        many=True,
        required=False,
        max_length=rules.MAX_PARTIAL_LINES,
        error_messages={
            "not_a_list": "ردیف‌ها معتبر نیست.",
            "null": "ردیف‌ها معتبر نیست.",
            "max_length": "تعداد ردیف‌ها بیش از حد مجاز است.",
        },
    )


MAX_COUNTS_PER_REQUEST = 500


class StocktakeCountInputSerializer(StrictSerializer):
    """One counted line. A missing note keeps the old note."""

    line_id = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("ردیف"),
    )
    counted_quantity = serializers.CharField(
        max_length=30,
        error_messages=_messages("مقدار شمارش"),
    )
    note = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=MAX_TEXT_LENGTH,
        error_messages=_messages("یادداشت"),
    )


class StocktakeCountsSerializer(StrictSerializer):
    """Body of the count call. The counting rules live in the service."""

    counts = StocktakeCountInputSerializer(
        many=True,
        allow_empty=False,
        max_length=MAX_COUNTS_PER_REQUEST,
        error_messages={
            "required": "فهرست شمارش الزامی است.",
            "not_a_list": "فهرست شمارش معتبر نیست.",
            "null": "فهرست شمارش الزامی است.",
            "empty": "دست‌کم یک ردیف شمارش لازم است.",
            "max_length": "تعداد ردیف‌های شمارش بیش از حد مجاز است.",
        },
    )


class StocktakeRejectSerializer(StrictSerializer):
    """Body of a rejection; the minimum length is checked by the rules."""

    reason = serializers.CharField(
        max_length=MAX_TEXT_LENGTH,
        error_messages=_messages("دلیل رد"),
    )


# ---------------------------------------------------------------- output


class StocktakeSerializer(serializers.ModelSerializer):
    """A stocktake as the list shows it.

    Every actor id is shown as it is. The platform API uses this one; the
    seller API uses the Seller classes below, which hide platform staff.
    """

    warehouse = StockWarehouseSerializer(read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(
        source="get_status_display", read_only=True
    )
    created_by_id = serializers.IntegerField(read_only=True)
    submitted_by_id = serializers.IntegerField(read_only=True)
    applied_by_id = serializers.IntegerField(read_only=True)
    rejected_by_id = serializers.IntegerField(read_only=True)
    cancelled_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Stocktake
        fields = [
            "id",
            "warehouse",
            "kind",
            "kind_label",
            "status",
            "status_label",
            "note",
            "rejection_reason",
            "created_by_id",
            "submitted_by_id",
            "applied_by_id",
            "rejected_by_id",
            "cancelled_by_id",
            "created_at",
            "submitted_at",
            "applied_at",
            "rejected_at",
            "cancelled_at",
            "updated_at",
        ]


class StocktakeDetailSerializer(StocktakeSerializer):
    """Adds line totals. context["counts"] comes from get_stocktake_counts."""

    line_count = serializers.SerializerMethodField()
    counted_count = serializers.SerializerMethodField()
    discrepancy_count = serializers.SerializerMethodField()

    class Meta(StocktakeSerializer.Meta):
        fields = StocktakeSerializer.Meta.fields + [
            "line_count",
            "counted_count",
            "discrepancy_count",
        ]

    def get_line_count(self, obj) -> int:
        return self.context["counts"]["line_count"]

    def get_counted_count(self, obj) -> int:
        return self.context["counts"]["counted_count"]

    def get_discrepancy_count(self, obj) -> int:
        return self.context["counts"]["discrepancy_count"]


class _SellerIdentityMixin:
    """Shows an actor id only when it is one of the store's own people.

    context["member_ids"] comes from get_store_member_user_ids. Without it
    every actor id is hidden.
    """

    ACTOR_FIELDS = (
        "created_by_id",
        "submitted_by_id",
        "applied_by_id",
        "rejected_by_id",
        "cancelled_by_id",
    )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        member_ids = self.context.get("member_ids", ())
        for name in self.ACTOR_FIELDS:
            if data.get(name) not in member_ids:
                data[name] = None
        return data


class SellerStocktakeSerializer(_SellerIdentityMixin, StocktakeSerializer):
    """A stocktake in the list, as the seller sees it."""


class SellerStocktakeDetailSerializer(
    _SellerIdentityMixin, StocktakeDetailSerializer
):
    """A stocktake with line totals, as the seller sees it."""


class StocktakeLineSerializer(serializers.ModelSerializer):
    variant = StockVariantSerializer(read_only=True)
    unit = StockUnitSerializer(source="variant.product.unit", read_only=True)
    owner_store_id = serializers.IntegerField(source="owner_id", read_only=True)
    discrepancy = serializers.DecimalField(
        max_digits=13, decimal_places=3, read_only=True, allow_null=True
    )

    class Meta:
        model = StocktakeLine
        fields = [
            "id",
            "variant",
            "unit",
            "owner_store_id",
            "expected_quantity",
            "counted_quantity",
            "discrepancy",
            "note",
        ]