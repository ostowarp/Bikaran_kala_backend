"""Serializers of the stock API: query filters, adjust bodies and output."""

from rest_framework import serializers

from apps.catalog.models import ProductVariant, Unit
from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.locations import rules as location_rules
from apps.inventory.models import StockItem, StockMovement, Warehouse
from apps.stores.models import Store

PLATFORM = "platform"
MAX_ID = 2_147_483_647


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
    }


def _id(label):
    return serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        error_messages=_messages(label),
    )


# ---------------------------------------------------------------- query


class StockQuerySerializer(serializers.Serializer):
    """Filters of a stock list. Unknown query keys (page, ...) are ignored."""

    warehouse_id = _id("شناسه انبار")
    variant_id = _id("شناسه واریانت")
    include_zero = serializers.BooleanField(
        required=False,
        default=False,
        error_messages=_messages("include_zero"),
    )


class SellerStockQuerySerializer(StockQuerySerializer):
    """The seller list can also filter by a location code."""

    location_code = serializers.CharField(
        required=False,
        allow_blank=True,
        error_messages=_messages("کد محل"),
    )

    def validate_location_code(self, value):
        """Return the code key: a-03 and A-3 are the same place."""
        if not value:
            raise serializers.ValidationError(
                "کد محل نمی‌تواند خالی باشد."
            )
        try:
            return location_rules.make_code_key(value)
        except location_rules.LocationRuleError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class MovementQuerySerializer(serializers.Serializer):
    """Filters of a movement list."""

    warehouse_id = _id("شناسه انبار")
    variant_id = _id("شناسه واریانت")
    kind = serializers.ChoiceField(
        choices=StockMovement.Kind.choices,
        required=False,
        error_messages=_messages("نوع حرکت"),
    )


class _AdminOwnerFilter(serializers.Serializer):
    """owner=platform or store=<id>; both together is an error."""

    owner = serializers.ChoiceField(
        choices=[PLATFORM],
        required=False,
        error_messages=_messages("owner"),
    )
    store = serializers.PrimaryKeyRelatedField(
        queryset=Store.objects.all(),
        required=False,
        error_messages=_messages("فروشگاه"),
    )

    def validate(self, attrs):
        if attrs.get("owner") and attrs.get("store") is not None:
            raise serializers.ValidationError(
                {"store": ["فیلتر owner و store را نمی‌توان با هم داد."]}
            )
        return attrs


class AdminStockQuerySerializer(_AdminOwnerFilter, StockQuerySerializer):
    pass


class AdminMovementQuerySerializer(_AdminOwnerFilter, MovementQuerySerializer):
    pass


# ---------------------------------------------------------------- input


class _StockBody(StrictSerializer):
    variant_id = serializers.PrimaryKeyRelatedField(
        source="variant",
        queryset=ProductVariant.objects.all(),
        error_messages=_messages("واریانت کالا"),
    )
    # A signed change, not the final count. Text is used so that the rule
    # layer decides about decimals; JSON numbers are turned into text.
    change = serializers.CharField(
        max_length=30, error_messages=_messages("مقدار تغییر")
    )


class StockAdjustSerializer(_StockBody):
    """Seller body. The warehouse must be one of the store's own."""

    warehouse_id = serializers.PrimaryKeyRelatedField(
        source="warehouse",
        queryset=Warehouse.objects.none(),
        error_messages={
            **_messages("انبار"),
            "does_not_exist": "انبار شما پیدا نشد.",
        },
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        error_messages=_messages("دلیل"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        store = self.context.get("store")
        if store is not None:
            self.fields["warehouse_id"].queryset = Warehouse.objects.filter(
                store=store
            )


class AdminStockAdjustSerializer(_StockBody):
    """Platform body. owner_store_id empty means the platform's own stock."""

    warehouse_id = serializers.PrimaryKeyRelatedField(
        source="warehouse",
        queryset=Warehouse.objects.all(),
        error_messages=_messages("انبار"),
    )
    owner_store_id = serializers.PrimaryKeyRelatedField(
        source="owner_store",
        queryset=Store.objects.all(),
        allow_null=True,
        default=None,
        error_messages=_messages("فروشگاه مالک"),
    )
    reason = serializers.CharField(error_messages=_messages("دلیل"))


# --------------------------------------------------------------- output


class StockWarehouseSerializer(serializers.ModelSerializer):
    """Name and address are shown for central warehouses to every seller."""

    is_central = serializers.BooleanField(read_only=True)

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "name",
            "province",
            "city",
            "address",
            "postal_code",
            "is_active",
            "is_central",
        ]


class StockVariantSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = ProductVariant
        fields = ["id", "name", "product_id", "product_name"]


class StockUnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["code", "name", "symbol", "allows_decimal"]


class StockItemSerializer(serializers.ModelSerializer):
    warehouse = StockWarehouseSerializer(read_only=True)
    variant = StockVariantSerializer(read_only=True)
    unit = StockUnitSerializer(source="variant.product.unit", read_only=True)
    owner_store_id = serializers.IntegerField(source="owner_id", read_only=True)

    class Meta:
        model = StockItem
        fields = [
            "id",
            "warehouse",
            "variant",
            "unit",
            "quantity",
            "owner_store_id",
            "updated_at",
        ]


class SellerStockItemSerializer(StockItemSerializer):
    """The seller list also shows how much of a row lies in locations."""

    placed = serializers.DecimalField(
        max_digits=15, decimal_places=3, read_only=True
    )
    unplaced = serializers.DecimalField(
        max_digits=15, decimal_places=3, read_only=True
    )

    class Meta(StockItemSerializer.Meta):
        fields = [*StockItemSerializer.Meta.fields, "placed", "unplaced"]


class StockMovementSerializer(serializers.ModelSerializer):
    """Platform view of a movement: the actor id is visible."""

    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    is_platform = serializers.SerializerMethodField()
    warehouse = StockWarehouseSerializer(
        source="stock_item.warehouse", read_only=True
    )
    variant = StockVariantSerializer(source="stock_item.variant", read_only=True)
    owner_store_id = serializers.IntegerField(
        source="stock_item.owner_id", read_only=True
    )
    actor_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "kind",
            "kind_label",
            "is_platform",
            "change",
            "quantity_after",
            "reason",
            "warehouse",
            "variant",
            "owner_store_id",
            "actor_id",
            "placement_sources",
            "created_at",
        ]

    def get_is_platform(self, obj) -> bool:
        return obj.kind == StockMovement.Kind.PLATFORM_ADJUSTMENT


class SellerStockMovementSerializer(StockMovementSerializer):
    """Seller view: only the store's own people are shown as actors."""

    actor_id = serializers.SerializerMethodField()

    def get_actor_id(self, obj) -> int | None:
        if obj.kind == StockMovement.Kind.PLATFORM_ADJUSTMENT:
            return None
        if obj.stock_item.warehouse.is_central:
            return None
        if obj.actor_id in self.context.get("member_ids", ()):
            return obj.actor_id
        return None