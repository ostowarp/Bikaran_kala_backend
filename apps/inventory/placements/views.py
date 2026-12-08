"""Seller API for where the units of one stock row lie in the warehouse."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .serializers import (
    MoveBodySerializer,
    PlaceBodySerializer,
    PlacementSummarySerializer,
    RemoveBodySerializer,
)

VIEW_PERMISSION = "inventory.stock.view"
ADJUST_PERMISSION = "inventory.stock.adjust"


def _get_item_or_404(store, stock_item_id):
    item = selectors.get_store_stock_item(store, stock_item_id)
    if item is None:
        raise NotFound("موجودی پیدا نشد.")
    return item


class StorePlacementListView(APIView):
    """Where the units of one stock row of the store are placed."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PlacementSummarySerializer})
    def get(self, request, pk, stock_item_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        item = _get_item_or_404(store, stock_item_id)
        summary = selectors.placement_summary(item)
        return Response(PlacementSummarySerializer(summary).data)


def _apply(request, pk, stock_item_id, serializer_class, service):
    store = get_store_with_permission(request.user, pk, ADJUST_PERMISSION)
    item = _get_item_or_404(store, stock_item_id)
    serializer = serializer_class(data=request.data, context={"store": store})
    serializer.is_valid(raise_exception=True)
    service(
        actor=request.user,
        store=store,
        stock_item=item,
        **serializer.validated_data,
    )
    summary = selectors.placement_summary(item)
    return Response(PlacementSummarySerializer(summary).data)


class StorePlacementPlaceView(APIView):
    """Put units of the stock row into a location."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=PlaceBodySerializer,
        responses={200: PlacementSummarySerializer},
    )
    def post(self, request, pk, stock_item_id):
        return _apply(
            request, pk, stock_item_id,
            PlaceBodySerializer, services.place_stock,
        )


class StorePlacementMoveView(APIView):
    """Move units between two locations of the same warehouse."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=MoveBodySerializer,
        responses={200: PlacementSummarySerializer},
    )
    def post(self, request, pk, stock_item_id):
        return _apply(
            request, pk, stock_item_id,
            MoveBodySerializer, services.move_stock,
        )


class StorePlacementRemoveView(APIView):
    """Take units out of a location (they become unplaced)."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=RemoveBodySerializer,
        responses={200: PlacementSummarySerializer},
    )
    def post(self, request, pk, stock_item_id):
        return _apply(
            request, pk, stock_item_id,
            RemoveBodySerializer, services.remove_stock,
        )