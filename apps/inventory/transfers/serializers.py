"""Serializers of the transfer API."""

from rest_framework import serializers

from apps.catalog.models import ProductVariant, StoreProduct
from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import StockTransfer, StockTransferLine, Warehouse
from apps.inventory.stock.serializers import (
    MAX_ID,
    StockUnitSerializer,
    StockVariantSerializer,
    StockWarehouseSerializer,
)
from apps.inventory.transfers import rules

SELLER_TRANSFER_KINDS = [
    (value, label)
    for value, label in StockTransfer.Kind.choices
    if value != StockTransfer.Kind.PLATFORM_INTERNAL
]

# action -> the output field that holds the user who did that step
ACTOR_FIELDS = {
    "approve": "approved_by_id",
    "reject": "rejected_by_id",
    "cancel": "cancelled_by_id",
    "ship": "shipped_by_id",
    "receive": "received_by_id",
}


def _messages(label):
    return {
        "required": f"{label} الزامی است.",
        "null": f"{label} الزامی است.",
        "blank": f"{label} الزامی است.",
        "invalid": f"{label} معتبر نیست.",
        "incorrect_type": f"{label} معتبر نیست.",
        "does_not_exist": f"{label} پیدا نشد.",
        "min_value": f"{label} معتبر نیست.",
        "max_value": f"{label} معتبر نیست.",
        "invalid_choice": f"{label} معتبر نیست.",
        "max_length": f"{label} بیش از حد مجاز طولانی است.",
    }


def _warehouse_id(label):
    return serializers.IntegerField(
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages(label),
    )


# --------------------------------------------------------------- central


class CentralWarehouseSerializer(serializers.ModelSerializer):
    """A central warehouse as a seller sees it. Name and address are public."""

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "name",
            "province",
            "city",
            "address",
            "postal_code",
            "is_default",
        ]


# ----------------------------------------------------------------- input


class StoreTransferQuerySerializer(serializers.Serializer):
    """Filters of a transfer list. Unknown query keys (page, ...) are ignored."""

    status = serializers.ChoiceField(
        choices=StockTransfer.Status.choices,
        required=False,
        error_messages=_messages("وضعیت"),
    )
    kind = serializers.ChoiceField(
        choices=SELLER_TRANSFER_KINDS,
        required=False,
        error_messages=_messages("نوع انتقال"),
    )
    warehouse_id = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("شناسه انبار"),
    )


class StoreVariantField(serializers.PrimaryKeyRelatedField):
    """A variant id that must belong to a product of context["store"]."""

    def get_queryset(self):
        store = self.context.get("store")
        if store is None:
            return ProductVariant.objects.none()
        mine = StoreProduct.objects.filter(store=store).values("variant_id")
        return ProductVariant.objects.filter(pk__in=mine)


class TransferLineInputSerializer(StrictSerializer):
    variant_id = StoreVariantField(
        source="variant",
        error_messages=_messages("واریانت"),
    )
    quantity = serializers.CharField(
        max_length=30,
        error_messages=_messages("تعداد"),
    )


class EmptyBodySerializer(StrictSerializer):
    """Body of cancel and of the platform ship: any key gives a 400."""


class TransferReceiveSerializer(StrictSerializer):
    """Body of receive. No lines means everything that was sent arrived."""

    lines = TransferLineInputSerializer(
        many=True,
        required=False,
        allow_empty=False,
        max_length=rules.MAX_LINES,
    )
    discrepancy_note = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=rules.MAX_TEXT_LENGTH,
        error_messages=_messages("یادداشت اختلاف"),
    )

    def validate_lines(self, lines):
        variant_ids = [line["variant"].pk for line in lines]
        if len(set(variant_ids)) != len(variant_ids):
            raise serializers.ValidationError(
                "یک کالا بیش از یک بار آمده است."
            )
        return lines

    def received_amounts(self):
        """{variant_id: quantity}, or None when the body has no lines."""
        lines = self.validated_data.get("lines")
        if lines is None:
            return None
        return {line["variant"].pk: line["quantity"] for line in lines}


class TransferCreateLineSerializer(TransferLineInputSerializer):
    """A line of a new transfer. A place is only for instant transfers."""

    location_id = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("محل"),
    )


class TransferShipLineSerializer(StrictSerializer):
    """Where one line is taken from when it is shipped."""

    variant_id = StoreVariantField(
        source="variant",
        error_messages=_messages("واریانت"),
    )
    location_id = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages("محل"),
    )


class TransferShipSerializer(StrictSerializer):
    """Body of the seller ship. No lines means automatic taking."""

    lines = TransferShipLineSerializer(
        many=True,
        required=False,
        allow_empty=False,
        max_length=rules.MAX_LINES,
    )

    def validate_lines(self, lines):
        variant_ids = [line["variant"].pk for line in lines]
        if len(set(variant_ids)) != len(variant_ids):
            raise serializers.ValidationError(
                "یک کالا بیش از یک بار آمده است."
            )
        return lines

    def locations(self):
        """{variant_id: location_id}, or None when the body has no lines."""
        lines = self.validated_data.get("lines")
        if lines is None:
            return None
        return {line["variant"].pk: line["location_id"] for line in lines}


class StoreTransferCreateSerializer(StrictSerializer):
    kind = serializers.ChoiceField(
        choices=SELLER_TRANSFER_KINDS,
        error_messages=_messages("نوع انتقال"),
    )
    from_warehouse_id = _warehouse_id("انبار مبدأ")
    to_warehouse_id = _warehouse_id("انبار مقصد")
    lines = TransferCreateLineSerializer(
        many=True,
        allow_empty=False,
        max_length=rules.MAX_LINES,
    )
    note = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=rules.MAX_TEXT_LENGTH,
        error_messages=_messages("یادداشت"),
    )

    def validate_lines(self, lines):
        variant_ids = [line["variant"].pk for line in lines]
        if len(variant_ids) != len(set(variant_ids)):
            raise serializers.ValidationError(
                "واریانت تکراری در یک انتقال مجاز نیست."
            )
        return lines

    def validate(self, attrs):
        kind = attrs["kind"]
        has_place = any("location_id" in line for line in attrs["lines"])
        if has_place and kind != StockTransfer.Kind.SELLER_INTERNAL:
            raise serializers.ValidationError(
                {"lines": [
                    "در این نوع انتقال، محل هنگام ارسال انتخاب می‌شود."
                ]}
            )
        return attrs

    def locations(self):
        """{variant_id: location_id} of the lines that name a place."""
        return {
            line["variant"].pk: line["location_id"]
            for line in self.validated_data["lines"]
            if "location_id" in line
        }


# ---------------------------------------------------------------- output


class TransferLineSerializer(serializers.ModelSerializer):
    variant = StockVariantSerializer(read_only=True)
    unit = StockUnitSerializer(
        source="variant.product.unit",
        read_only=True,
    )

    class Meta:
        model = StockTransferLine
        fields = [
            "variant",
            "unit",
            "quantity_requested",
            "quantity_sent",
            "quantity_received",
        ]


class SellerTransferLineSerializer(TransferLineSerializer):
    """Seller view of a line: also shows where the units were taken from."""

    taken_from = serializers.SerializerMethodField()

    class Meta(TransferLineSerializer.Meta):
        fields = [*TransferLineSerializer.Meta.fields, "taken_from"]

    def get_taken_from(self, line) -> dict | None:
        """None until shipped, and for a central warehouse (no places)."""
        return getattr(line, "taken_sources", None) or None


class BaseStockTransferSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(
        source="get_kind_display",
        read_only=True,
    )
    status_label = serializers.CharField(
        source="get_status_display",
        read_only=True,
    )
    from_warehouse = StockWarehouseSerializer(read_only=True)
    to_warehouse = StockWarehouseSerializer(read_only=True)
    owner_store_id = serializers.IntegerField(
        source="owner_id",
        read_only=True,
    )
    requested_by_id = serializers.IntegerField(read_only=True)
    approved_by_id = serializers.IntegerField(read_only=True)
    rejected_by_id = serializers.IntegerField(read_only=True)
    cancelled_by_id = serializers.IntegerField(read_only=True)
    shipped_by_id = serializers.IntegerField(read_only=True)
    received_by_id = serializers.IntegerField(read_only=True)
    lines = TransferLineSerializer(many=True, read_only=True)

    class Meta:
        model = StockTransfer
        fields = [
            "id",
            "kind",
            "kind_label",
            "status",
            "status_label",
            "from_warehouse",
            "to_warehouse",
            "owner_store_id",
            "note",
            "rejection_reason",
            "discrepancy_note",
            "requested_by_id",
            "approved_by_id",
            "rejected_by_id",
            "cancelled_by_id",
            "shipped_by_id",
            "received_by_id",
            "approved_at",
            "rejected_at",
            "cancelled_at",
            "shipped_at",
            "received_at",
            "created_at",
            "updated_at",
            "lines",
        ]


class AdminStockTransferSerializer(BaseStockTransferSerializer):
    """Platform view: every user id is shown."""


class SellerStockTransferSerializer(BaseStockTransferSerializer):
    """Seller view: a step done by the platform side hides the admin's id."""

    lines = SellerTransferLineSerializer(many=True, read_only=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        sides = rules.ACTION_SIDES.get(instance.kind, {})
        for action, field in ACTOR_FIELDS.items():
            if sides.get(action) == rules.PLATFORM:
                data[field] = None
        return data