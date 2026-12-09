"""Seller API of stock transfers."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.inventory.warehouses import selectors as warehouse_selectors

from . import rules, selectors, services
from .serializers import (
    CentralWarehouseSerializer,
    EmptyBodySerializer,
    SellerStockTransferSerializer,
    StoreTransferCreateSerializer,
    StoreTransferQuerySerializer,
    TransferReceiveSerializer,
    TransferShipSerializer,
)

CREATE_PERMISSION = "inventory.transfer.create"
VIEW_PERMISSION = "inventory.transfer.view"
APPROVE_PERMISSION = "inventory.transfer.approve"

SELLER_INTERNAL = "seller_internal"


def _store_warehouse(store, warehouse_id):
    return warehouse_selectors.get_store_warehouse(store, warehouse_id)


def _central_warehouse(store, warehouse_id):
    return warehouse_selectors.get_central_warehouse(warehouse_id)


# kind -> (finder of the source warehouse, finder of the target warehouse)
WAREHOUSE_FINDERS = {
    SELLER_INTERNAL: (_store_warehouse, _store_warehouse),
    "seller_to_platform": (_store_warehouse, _central_warehouse),
    "return_to_seller": (_central_warehouse, _store_warehouse),
}


def _find_warehouse(finder, store, warehouse_id, field):
    warehouse = finder(store, warehouse_id)
    if warehouse is None:
        raise ValidationError({field: ["انبار انتخاب‌شده معتبر نیست."]})
    return warehouse


def _permission_for_create(data):
    """The raw kind picks the permission, before the body is validated."""
    raw_kind = data.get("kind") if hasattr(data, "get") else None
    if raw_kind == SELLER_INTERNAL:
        return APPROVE_PERMISSION
    return CREATE_PERMISSION


class StoreCentralWarehouseListView(APIView):
    """Active central warehouses a seller can send goods to."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: CentralWarehouseSerializer(many=True)})
    def get(self, request, pk):
        get_store_with_permission(request.user, pk, CREATE_PERMISSION)
        warehouses = warehouse_selectors.list_central_warehouses(is_active=True)
        return paginate(request, warehouses, CentralWarehouseSerializer)


class StoreTransferListCreateView(APIView):
    """List and create transfers owned by one store."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[StoreTransferQuerySerializer],
        responses={200: SellerStockTransferSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        query = read_query(StoreTransferQuerySerializer, request)
        transfers = selectors.list_store_transfers(
            store,
            status=query.get("status"),
            kind=query.get("kind"),
            warehouse_id=query.get("warehouse_id"),
        )
        return paginate(request, transfers, SellerStockTransferSerializer)

    @extend_schema(
        request=StoreTransferCreateSerializer,
        responses={201: SellerStockTransferSerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(
            request.user, pk, _permission_for_create(request.data)
        )
        serializer = StoreTransferCreateSerializer(
            data=request.data, context={"store": store}
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        kind = data["kind"]

        find_from, find_to = WAREHOUSE_FINDERS[kind]
        from_warehouse = _find_warehouse(
            find_from, store, data["from_warehouse_id"], "from_warehouse_id"
        )
        to_warehouse = _find_warehouse(
            find_to, store, data["to_warehouse_id"], "to_warehouse_id"
        )

        service = (
            services.create_instant_transfer
            if kind == SELLER_INTERNAL
            else services.request_transfer
        )
        extra = {}
        if kind == SELLER_INTERNAL:
            extra["locations"] = serializer.locations()
        transfer = service(
            actor=request.user,
            kind=kind,
            from_warehouse=from_warehouse,
            to_warehouse=to_warehouse,
            owner=store,
            lines=data["lines"],
            note=data["note"],
            **extra,
        )
        fresh = selectors.get_store_transfer(store, transfer.pk)
        return Response(
            SellerStockTransferSerializer(fresh).data,
            status=status.HTTP_201_CREATED,
        )


class StoreTransferDetailView(APIView):
    """Details of one transfer owned by the store."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: SellerStockTransferSerializer})
    def get(self, request, pk, transfer_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        transfer = selectors.get_store_transfer(store, transfer_id)
        if transfer is None:
            raise NotFound("انتقال پیدا نشد.")
        return Response(SellerStockTransferSerializer(transfer).data)


def _get_transfer(request, pk, transfer_id):
    """The store's own transfer for a workflow step, or 404."""
    store = get_store_with_permission(request.user, pk, CREATE_PERMISSION)
    transfer = selectors.get_store_transfer(store, transfer_id)
    if transfer is None:
        raise NotFound("انتقال پیدا نشد.")
    return store, transfer


def _respond(store, transfer):
    """Read the transfer again so the answer shows the new state."""
    fresh = selectors.get_store_transfer(store, transfer.pk)
    return Response(SellerStockTransferSerializer(fresh).data)


class StoreTransferCancelView(APIView):
    """The seller cancels a transfer that is still requested."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: SellerStockTransferSerializer},
    )
    def post(self, request, pk, transfer_id):
        store, transfer = _get_transfer(request, pk, transfer_id)
        EmptyBodySerializer(data=request.data).is_valid(raise_exception=True)
        services.cancel_transfer(actor=request.user, transfer=transfer)
        return _respond(store, transfer)


class StoreTransferShipView(APIView):
    """The seller ships a transfer. Only the seller side may ship it."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=TransferShipSerializer,
        responses={200: SellerStockTransferSerializer},
    )
    def post(self, request, pk, transfer_id):
        store, transfer = _get_transfer(request, pk, transfer_id)
        serializer = TransferShipSerializer(
            data=request.data, context={"store": store}
        )
        serializer.is_valid(raise_exception=True)
        services.ship_transfer(
            actor=request.user,
            transfer=transfer,
            side=rules.SELLER,
            locations=serializer.locations(),
        )
        return _respond(store, transfer)


class StoreTransferReceiveView(APIView):
    """The seller receives a transfer. Only the seller side may receive it."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=TransferReceiveSerializer,
        responses={200: SellerStockTransferSerializer},
    )
    def post(self, request, pk, transfer_id):
        store, transfer = _get_transfer(request, pk, transfer_id)
        serializer = TransferReceiveSerializer(
            data=request.data, context={"store": store}
        )
        serializer.is_valid(raise_exception=True)
        services.receive_transfer(
            actor=request.user,
            transfer=transfer,
            side=rules.SELLER,
            received=serializer.received_amounts(),
            discrepancy_note=serializer.validated_data.get(
                "discrepancy_note", ""
            ),
        )
        return _respond(store, transfer)