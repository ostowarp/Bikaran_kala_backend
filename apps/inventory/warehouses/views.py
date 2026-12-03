"""Seller API for warehouses of one store."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .serializers import (
    WarehouseCreateSerializer,
    WarehouseSerializer,
    WarehouseUpdateSerializer,
)

VIEW_PERMISSION = "inventory.warehouse.view"
MANAGE_PERMISSION = "inventory.warehouse.manage"


def _get_warehouse_or_404(user, store_id, warehouse_id, permission):
    store = get_store_with_permission(user, store_id, permission)
    warehouse = selectors.get_store_warehouse(store, warehouse_id)
    if warehouse is None:
        raise NotFound("انبار پیدا نشد.")
    return warehouse


def _run_action(request, pk, warehouse_id, service):
    warehouse = _get_warehouse_or_404(
        request.user, pk, warehouse_id, MANAGE_PERMISSION
    )
    warehouse = service(actor=request.user, warehouse=warehouse)
    return Response(WarehouseSerializer(warehouse).data)


class StoreWarehouseListCreateView(APIView):
    """List the warehouses of a store and add a new one."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: WarehouseSerializer(many=True)})
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        warehouses = selectors.list_store_warehouses(store)
        return Response(WarehouseSerializer(warehouses, many=True).data)

    @extend_schema(
        request=WarehouseCreateSerializer, responses={201: WarehouseSerializer}
    )
    def post(self, request, pk):
        store = get_store_with_permission(request.user, pk, MANAGE_PERMISSION)
        serializer = WarehouseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = services.create_warehouse(
            actor=request.user, store=store, **serializer.validated_data
        )
        return Response(
            WarehouseSerializer(warehouse).data, status=status.HTTP_201_CREATED
        )


class StoreWarehouseDetailView(APIView):
    """Show and edit one warehouse. There is no delete."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: WarehouseSerializer})
    def get(self, request, pk, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, VIEW_PERMISSION
        )
        return Response(WarehouseSerializer(warehouse).data)

    @extend_schema(
        request=WarehouseUpdateSerializer, responses={200: WarehouseSerializer}
    )
    def patch(self, request, pk, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, MANAGE_PERMISSION
        )
        serializer = WarehouseUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = services.update_warehouse(
            actor=request.user,
            warehouse=warehouse,
            changes=serializer.validated_data,
        )
        return Response(WarehouseSerializer(warehouse).data)


class StoreWarehouseSetDefaultView(APIView):
    """Make this warehouse the default of the store."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, pk, warehouse_id):
        return _run_action(request, pk, warehouse_id, services.set_default_warehouse)


class StoreWarehouseActivateView(APIView):
    """Activate this warehouse."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, pk, warehouse_id):
        return _run_action(request, pk, warehouse_id, services.activate_warehouse)


class StoreWarehouseDeactivateView(APIView):
    """Deactivate this warehouse. The default warehouse cannot be deactivated."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: WarehouseSerializer})
    def post(self, request, pk, warehouse_id):
        return _run_action(request, pk, warehouse_id, services.deactivate_warehouse)