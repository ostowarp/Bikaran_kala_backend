"""Seller API for the stock of one store."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .serializers import (
    MovementQuerySerializer,
    SellerStockItemSerializer,
    SellerStockMovementSerializer,
    SellerStockQuerySerializer,
    StockAdjustSerializer,
)
from .view_helpers import paginate, read_query

VIEW_PERMISSION = "inventory.stock.view"
ADJUST_PERMISSION = "inventory.stock.adjust"
MOVEMENT_PERMISSION = "inventory.movement.view"


class StoreStockListView(APIView):
    """Stock rows of the store, including its rows in central warehouses."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[SellerStockQuerySerializer],
        responses={200: SellerStockItemSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        query = read_query(SellerStockQuerySerializer, request)
        items = selectors.list_store_stock(
            store,
            warehouse_id=query.get("warehouse_id"),
            variant_id=query.get("variant_id"),
            include_zero=query.get("include_zero", False),
            location_key=query.get("location_code"),
        )
        return paginate(request, items, SellerStockItemSerializer)


class StoreStockAdjustView(APIView):
    """Change the stock of the store's own warehouse by a signed amount."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=StockAdjustSerializer,
        responses={201: SellerStockMovementSerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(request.user, pk, ADJUST_PERMISSION)
        serializer = StockAdjustSerializer(
            data=request.data, context={"store": store}
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        movement = services.adjust_stock(
            actor=request.user,
            store=store,
            warehouse=data["warehouse"],
            variant=data["variant"],
            change=data["change"],
            reason=data["reason"],
        )
        member_ids = selectors.get_store_member_user_ids(store)
        return Response(
            SellerStockMovementSerializer(
                movement, context={"member_ids": member_ids}
            ).data,
            status=status.HTTP_201_CREATED,
        )


class StoreStockMovementListView(APIView):
    """Movement history of the store's rows, newest first."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[MovementQuerySerializer],
        responses={200: SellerStockMovementSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, MOVEMENT_PERMISSION)
        query = read_query(MovementQuerySerializer, request)
        movements = selectors.list_store_movements(
            store,
            warehouse_id=query.get("warehouse_id"),
            variant_id=query.get("variant_id"),
            kind=query.get("kind"),
        )
        return paginate(
            request,
            movements,
            SellerStockMovementSerializer,
            context={"member_ids": selectors.get_store_member_user_ids(store)},
        )