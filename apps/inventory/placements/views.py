"""Seller API for where the units of one stock row lie in the warehouse."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_store_permission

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
MANAGE_PERMISSION = "inventory.warehouse.manage"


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


def _place(
    *,
    actor,
    store,
    stock_item,
    quantity,
    location=None,
    location_code=None,
    create_if_missing=False,
):
    if location is not None:
        return services.place_stock(
            actor=actor,
            store=store,
            stock_item=stock_item,
            location=location,
            quantity=quantity,
        )
    can_create = create_if_missing and has_store_permission(
        actor, store, MANAGE_PERMISSION
    )
    return services.place_stock_by_code(
        actor=actor,
        store=store,
        stock_item=stock_item,
        code=location_code,
        quantity=quantity,
        create=create_if_missing,
        can_create=can_create,
    )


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
            PlaceBodySerializer, _place,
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