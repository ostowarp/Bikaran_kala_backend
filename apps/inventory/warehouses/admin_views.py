"""Platform admin API for the central warehouses."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import selectors, services
from .serializers import (
    WarehouseCreateSerializer,
    WarehouseSerializer,
    WarehouseUpdateSerializer,
)

VIEW_PERMISSION = "platform.inventory.stock.view"
MANAGE_PERMISSION = "platform.inventory.stock.adjust"


def _get_warehouse_or_404(user, warehouse_id, permission):
    require_platform_permission(user, permission)
    warehouse = selectors.get_central_warehouse(warehouse_id)
    if warehouse is None:
        raise NotFound("انبار پیدا نشد.")
    return warehouse


def _run_action(request, warehouse_id, service):
    warehouse = _get_warehouse_or_404(request.user, warehouse_id, MANAGE_PERMISSION)
    warehouse = service(actor=request.user, warehouse=warehouse)
    return Response(WarehouseSerializer(warehouse).data)


class AdminWarehouseListCreateView(APIView):
    """List the central warehouses and add a new one."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: WarehouseSerializer(many=True)})
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        warehouses = selectors.list_central_warehouses()
        return Response(WarehouseSerializer(warehouses, many=True).data)

    @extend_schema(
        request=WarehouseCreateSerializer, responses={201: WarehouseSerializer}
    )
    def post(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = WarehouseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = services.create_warehouse(
            actor=request.user, store=None, **serializer.validated_data
        )
        return Response(
            WarehouseSerializer(warehouse).data, status=status.HTTP_201_CREATED
        )


class AdminWarehouseDetailView(APIView):
    """Show and edit one central warehouse. There is no delete."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: WarehouseSerializer})
    def get(self, request, warehouse_id):
        warehouse = _get_warehouse_or_404(request.user, warehouse_id, VIEW_PERMISSION)
        return Response(WarehouseSerializer(warehouse).data)

    @extend_schema(
        request=WarehouseUpdateSerializer, responses={200: WarehouseSerializer}
    )
    def patch(self, request, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, warehouse_id, MANAGE_PERMISSION
        )
        serializer = WarehouseUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = services.update_warehouse(
            actor=request.user,
            warehouse=warehouse,
            changes=serializer.validated_data,
        )
        return Response(WarehouseSerializer(warehouse).data)


class AdminWarehouseSetDefaultView(APIView):
    """Make this central warehouse the default one."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, warehouse_id):
        return _run_action(request, warehouse_id, services.set_default_warehouse)


class AdminWarehouseActivateView(APIView):
    """Activate this central warehouse."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, warehouse_id):
        return _run_action(request, warehouse_id, services.activate_warehouse)


class AdminWarehouseDeactivateView(APIView):
    """Deactivate this central warehouse. The default one cannot be deactivated."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, warehouse_id):
        return _run_action(request, warehouse_id, services.deactivate_warehouse)