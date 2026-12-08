from rest_framework import serializers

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