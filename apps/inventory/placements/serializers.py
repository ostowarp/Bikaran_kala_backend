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


def _location(label):
    return serializers.PrimaryKeyRelatedField(
        queryset=WarehouseLocation.objects.none(),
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
    location_fields = ("location",)
    location = _location("محل")


class MoveBodySerializer(_PlacementBody):
    location_fields = ("source", "target")
    source = _location("محل مبدأ")
    target = _location("محل مقصد")


class RemoveBodySerializer(_PlacementBody):
    location_fields = ("location",)
    location = _location("محل")