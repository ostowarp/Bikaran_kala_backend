"""Warehouses of any store for the platform admin: read and edit details.

The admin cannot create, delete, activate, deactivate or change the default
warehouse of a store here. The owner of a warehouse never changes.
"""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.stores.platform_admin import selectors as store_selectors

from . import selectors, services
from .serializers import WarehouseSerializer, WarehouseUpdateSerializer

VIEW_PERMISSION = "platform.inventory.stock.view"
EDIT_PERMISSION = "platform.inventory.stock.adjust"


def _get_store_or_404(user, store_id, permission):
    # Permission first, so a user without it cannot learn which stores exist.
    require_platform_permission(user, permission)
    store = store_selectors.get_store_for_admin(store_id)
    if store is None:
        raise NotFound("فروشگاه پیدا نشد.")
    return store


def _get_warehouse_or_404(user, store_id, warehouse_id, permission):
    store = _get_store_or_404(user, store_id, permission)
    warehouse = selectors.get_store_warehouse(store, warehouse_id)
    if warehouse is None:
        raise NotFound("انبار پیدا نشد.")
    return warehouse


class AdminStoreWarehouseListView(APIView):
    """List the warehouses of one store. Read-only."""

    @extend_schema(responses={200: WarehouseSerializer(many=True)})
    def get(self, request, store_id):
        store = _get_store_or_404(request.user, store_id, VIEW_PERMISSION)
        warehouses = selectors.list_store_warehouses(store)
        return Response(WarehouseSerializer(warehouses, many=True).data)


class AdminStoreWarehouseDetailView(APIView):
    """Show and edit one warehouse of a store. There is no delete."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: WarehouseSerializer})
    def get(self, request, store_id, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, store_id, warehouse_id, VIEW_PERMISSION
        )
        return Response(WarehouseSerializer(warehouse).data)

    @extend_schema(
        request=WarehouseUpdateSerializer, responses={200: WarehouseSerializer}
    )
    def patch(self, request, store_id, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, store_id, warehouse_id, EDIT_PERMISSION
        )
        serializer = WarehouseUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = services.update_warehouse(
            actor=request.user,
            warehouse=warehouse,
            changes=serializer.validated_data,
        )
        return Response(WarehouseSerializer(warehouse).data)