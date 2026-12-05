"""Platform admin API of stock transfers."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.inventory.stock.admin_views import ADJUST_PERMISSION, VIEW_PERMISSION
from apps.inventory.stock.serializers import PLATFORM
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.inventory.warehouses import selectors as warehouse_selectors

from . import rules, selectors, services
from .admin_serializers import (
    AdminTransferCreateSerializer,
    AdminTransferQuerySerializer,
    AdminTransferRejectSerializer,
)
from .serializers import (
    AdminStockTransferSerializer,
    EmptyBodySerializer,
    TransferReceiveSerializer,
)


def _central_warehouse(warehouse_id, field):
    warehouse = warehouse_selectors.get_central_warehouse(warehouse_id)
    if warehouse is None:
        raise ValidationError({field: ["انبار انتخاب‌شده معتبر نیست."]})
    return warehouse


def _find_transfer(transfer_id):
    transfer = selectors.get_transfer(transfer_id)
    if transfer is None:
        raise NotFound("انتقال پیدا نشد.")
    return transfer


def _get_transfer(request, transfer_id):
    """The transfer for a workflow step. The permission is checked first."""
    require_platform_permission(request.user, ADJUST_PERMISSION)
    return _find_transfer(transfer_id)


def _respond(transfer):
    """Read the transfer again so the answer shows the new state."""
    return Response(AdminStockTransferSerializer(
        selectors.get_transfer(transfer.pk)
    ).data)


class AdminTransferListCreateView(APIView):
    """List all transfers, or create an instant transfer between central warehouses."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[AdminTransferQuerySerializer],
        responses={200: AdminStockTransferSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        query = read_query(AdminTransferQuerySerializer, request)
        transfers = selectors.list_all_transfers(
            store=query.get("store"),
            platform=query.get("owner") == PLATFORM,
            status=query.get("status"),
            kind=query.get("kind"),
            warehouse_id=query.get("warehouse_id"),
        )
        return paginate(request, transfers, AdminStockTransferSerializer)

    @extend_schema(
        request=AdminTransferCreateSerializer,
        responses={201: AdminStockTransferSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, ADJUST_PERMISSION)
        serializer = AdminTransferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        transfer = services.create_instant_transfer(
            actor=request.user,
            kind=data["kind"],
            from_warehouse=_central_warehouse(
                data["from_warehouse_id"], "from_warehouse_id"
            ),
            to_warehouse=_central_warehouse(
                data["to_warehouse_id"], "to_warehouse_id"
            ),
            owner=None,
            lines=data["lines"],
            note=data.get("note", ""),
        )
        return Response(
            AdminStockTransferSerializer(transfer).data,
            status=status.HTTP_201_CREATED,
        )


class AdminTransferDetailView(APIView):
    """One transfer with every user id."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: AdminStockTransferSerializer})
    def get(self, request, transfer_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        transfer = _find_transfer(transfer_id)
        return Response(AdminStockTransferSerializer(transfer).data)


class AdminTransferApproveView(APIView):
    """The platform approves a requested transfer."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: AdminStockTransferSerializer},
    )
    def post(self, request, transfer_id):
        transfer = _get_transfer(request, transfer_id)
        EmptyBodySerializer(data=request.data).is_valid(raise_exception=True)
        services.approve_transfer(actor=request.user, transfer=transfer)
        return _respond(transfer)


class AdminTransferRejectView(APIView):
    """The platform rejects a requested transfer. A reason is required."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=AdminTransferRejectSerializer,
        responses={200: AdminStockTransferSerializer},
    )
    def post(self, request, transfer_id):
        transfer = _get_transfer(request, transfer_id)
        serializer = AdminTransferRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.reject_transfer(
            actor=request.user,
            transfer=transfer,
            reason=serializer.validated_data["reason"],
        )
        return _respond(transfer)


class AdminTransferShipView(APIView):
    """The platform ships a return. Only the platform side may ship it."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: AdminStockTransferSerializer},
    )
    def post(self, request, transfer_id):
        transfer = _get_transfer(request, transfer_id)
        EmptyBodySerializer(data=request.data).is_valid(raise_exception=True)
        services.ship_transfer(
            actor=request.user, transfer=transfer, side=rules.PLATFORM
        )
        return _respond(transfer)


class AdminTransferReceiveView(APIView):
    """The platform receives goods sent by a seller."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=TransferReceiveSerializer,
        responses={200: AdminStockTransferSerializer},
    )
    def post(self, request, transfer_id):
        transfer = _get_transfer(request, transfer_id)
        serializer = TransferReceiveSerializer(
            data=request.data, context={"store": transfer.owner}
        )
        serializer.is_valid(raise_exception=True)
        services.receive_transfer(
            actor=request.user,
            transfer=transfer,
            side=rules.PLATFORM,
            received=serializer.received_amounts(),
            discrepancy_note=serializer.validated_data.get(
                "discrepancy_note", ""
            ),
        )
        return _respond(transfer)