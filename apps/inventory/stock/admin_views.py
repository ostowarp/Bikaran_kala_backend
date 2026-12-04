"""Platform admin API for stock of all owners."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import selectors, services
from .serializers import (
    PLATFORM,
    AdminMovementQuerySerializer,
    AdminStockAdjustSerializer,
    AdminStockQuerySerializer,
    StockItemSerializer,
    StockMovementSerializer,
)
from .view_helpers import paginate, read_query

VIEW_PERMISSION = "platform.inventory.stock.view"
ADJUST_PERMISSION = "platform.inventory.stock.adjust"
MOVEMENT_PERMISSION = "platform.inventory.movement.view"


class AdminStockListView(APIView):
    """All stock rows. Filter with owner=platform or store=<id>."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[AdminStockQuerySerializer],
        responses={200: StockItemSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        query = read_query(AdminStockQuerySerializer, request)
        items = selectors.list_all_stock(
            store=query.get("store"),
            platform=query.get("owner") == PLATFORM,
            warehouse_id=query.get("warehouse_id"),
            variant_id=query.get("variant_id"),
            include_zero=query.get("include_zero", False),
        )
        return paginate(request, items, StockItemSerializer)


class AdminStockAdjustView(APIView):
    """Platform adjustment of any row. A reason is required."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=AdminStockAdjustSerializer,
        responses={201: StockMovementSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, ADJUST_PERMISSION)
        serializer = AdminStockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        movement = services.platform_adjust_stock(
            actor=request.user,
            owner=data["owner_store"],
            warehouse=data["warehouse"],
            variant=data["variant"],
            change=data["change"],
            reason=data["reason"],
        )
        return Response(
            StockMovementSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )


class AdminStockMovementListView(APIView):
    """All movements, newest first."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[AdminMovementQuerySerializer],
        responses={200: StockMovementSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, MOVEMENT_PERMISSION)
        query = read_query(AdminMovementQuerySerializer, request)
        movements = selectors.list_all_movements(
            store=query.get("store"),
            platform=query.get("owner") == PLATFORM,
            warehouse_id=query.get("warehouse_id"),
            variant_id=query.get("variant_id"),
            kind=query.get("kind"),
        )
        return paginate(request, movements, StockMovementSerializer)