"""Seller API for the locations of one warehouse."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.inventory.warehouses import selectors as warehouse_selectors

from . import selectors, services
from .serializers import (
    LocationCreateSerializer,
    LocationQuerySerializer,
    LocationSerializer,
    LocationUpdateSerializer,
)

VIEW_PERMISSION = "inventory.warehouse.view"
MANAGE_PERMISSION = "inventory.warehouse.manage"


def _get_warehouse_or_404(user, store_id, warehouse_id, permission):
    store = get_store_with_permission(user, store_id, permission)
    warehouse = warehouse_selectors.get_store_warehouse(store, warehouse_id)
    if warehouse is None:
        raise NotFound("انبار پیدا نشد.")
    return warehouse


def _get_location_or_404(warehouse, location_id):
    location = selectors.get_location(warehouse, location_id)
    if location is None:
        raise NotFound("محل پیدا نشد.")
    return location


class StoreLocationListCreateView(APIView):
    """List the locations of a warehouse and add a new one."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[LocationQuerySerializer],
        responses={200: LocationSerializer(many=True)},
    )
    def get(self, request, pk, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, VIEW_PERMISSION
        )
        query = read_query(LocationQuerySerializer, request)
        rows = selectors.list_locations(
            warehouse,
            prefix=query.get("prefix"),
            is_active=query.get("is_active"),
        )
        return paginate(request, rows, LocationSerializer)

    @extend_schema(
        request=LocationCreateSerializer, responses={201: LocationSerializer}
    )
    def post(self, request, pk, warehouse_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, MANAGE_PERMISSION
        )
        serializer = LocationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        location = services.create_location(
            actor=request.user,
            warehouse=warehouse,
            **serializer.validated_data,
        )
        return Response(
            LocationSerializer(location).data, status=status.HTTP_201_CREATED
        )


class StoreLocationDetailView(APIView):
    """Show one location. There is no delete."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: LocationSerializer})
    def get(self, request, pk, warehouse_id, location_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, VIEW_PERMISSION
        )
        location = _get_location_or_404(warehouse, location_id)
        return Response(LocationSerializer(location).data)

    @extend_schema(
        request=LocationUpdateSerializer, responses={200: LocationSerializer}
    )
    def patch(self, request, pk, warehouse_id, location_id):
        warehouse = _get_warehouse_or_404(
            request.user, pk, warehouse_id, MANAGE_PERMISSION
        )
        location = _get_location_or_404(warehouse, location_id)
        serializer = LocationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        location = services.rename_location(
            actor=request.user,
            location=location,
            **serializer.validated_data,
        )
        return Response(LocationSerializer(location).data)


def _toggle_location(request, pk, warehouse_id, location_id, is_active):
    warehouse = _get_warehouse_or_404(
        request.user, pk, warehouse_id, MANAGE_PERMISSION
    )
    location = _get_location_or_404(warehouse, location_id)
    location = services.set_location_active(
        actor=request.user, location=location, is_active=is_active
    )
    return Response(LocationSerializer(location).data)


class StoreLocationActivateView(APIView):
    """Activate this location."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: LocationSerializer})
    def post(self, request, pk, warehouse_id, location_id):
        return _toggle_location(
            request, pk, warehouse_id, location_id, True
        )


class StoreLocationDeactivateView(APIView):
    """Deactivate this location."""

    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: LocationSerializer})
    def post(self, request, pk, warehouse_id, location_id):
        return _toggle_location(
            request, pk, warehouse_id, location_id, False
        )