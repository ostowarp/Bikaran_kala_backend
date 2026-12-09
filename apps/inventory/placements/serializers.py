from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import StockPlacement, WarehouseLocation


class PlacementLocationSerializer(serializers.ModelSerializer):
    """The few location fields shown next to a placement."""

    class Meta:
        model = WarehouseLocation
        fields = ["id", "code", "name", "is_active"]
        read_only_fields = fields


class PlacementSerializer(serializers.ModelSerializer):
    """One row: how many units lie in one location."""

    location = PlacementLocationSerializer(read_only=True)

    class Meta:
        model = StockPlacement
        fields = ["id", "location", "quantity"]
        read_only_fields = fields


class PlacementSummarySerializer(serializers.Serializer):
    """A stock row with its placed and unplaced numbers."""

    stock_item_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3)
    placed = serializers.DecimalField(max_digits=12, decimal_places=3)
    unplaced = serializers.DecimalField(max_digits=12, decimal_places=3)
    placements = PlacementSerializer(many=True)


def _messages(label):
    return {
        "required": f"{label} الزامی است.",
        "null": f"{label} الزامی است.",
        "blank": f"{label} الزامی است.",
        "invalid": f"{label} معتبر نیست.",
        "incorrect_type": f"{label} معتبر نیست.",
    }


def _location(label, required=True):
    return serializers.PrimaryKeyRelatedField(
        queryset=WarehouseLocation.objects.none(),
        required=required,
        error_messages={
            **_messages(label),
            "does_not_exist": "محل پیدا نشد.",
        },
    )


class _PlacementBody(StrictSerializer):
    """Location ids are looked up among this store's locations only."""

    location_fields = ()
    quantity = serializers.CharField(
        max_length=30, error_messages=_messages("تعداد")
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        store = self.context.get("store")
        if store is not None:
            rows = WarehouseLocation.objects.filter(warehouse__store=store)
            for name in self.location_fields:
                self.fields[name].queryset = rows


class PlaceBodySerializer(_PlacementBody):
    """Name the location by id or by code; a code may create it."""

    location_fields = ("location",)
    location = _location("محل", required=False)
    location_code = serializers.CharField(
        required=False, error_messages=_messages("کد محل")
    )
    create_if_missing = serializers.BooleanField(
        default=False, error_messages=_messages("ساخت محل")
    )

    def to_internal_value(self, data):
        try:
            return super().to_internal_value(data)
        except serializers.ValidationError as exc:
            errors = dict(exc.detail)
            if hasattr(data, "keys") and not (
                "location" in data or "location_code" in data
            ):
                errors.setdefault("location", ["محل الزامی است."])
            raise serializers.ValidationError(errors)

    def validate(self, attrs):
        has_id = "location" in attrs
        has_code = "location_code" in attrs
        if not has_id and not has_code:
            raise serializers.ValidationError(
                {"location": ["محل الزامی است."]}
            )
        if has_id and has_code:
            raise serializers.ValidationError(
                {"location": ["فقط یکی از محل یا کد محل را بدهید."]}
            )
        if has_id and attrs["create_if_missing"]:
            raise serializers.ValidationError(
                {"create_if_missing": ["ساخت محل فقط با کد محل ممکن است."]}
            )
        return attrs


class MoveBodySerializer(_PlacementBody):
    location_fields = ("source", "target")
    source = _location("محل مبدأ")
    target = _location("محل مقصد")


class RemoveBodySerializer(_PlacementBody):
    location_fields = ("location",)
    location = _location("محل")