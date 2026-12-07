"""Seller API of stocktakes: read, start, count and change status."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock import selectors as stock_selectors
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.inventory.transfers.serializers import EmptyBodySerializer
from apps.inventory.warehouses import selectors as warehouse_selectors

from . import selectors, services
from .serializers import (
    SellerStocktakeDetailSerializer,
    SellerStocktakeSerializer,
    StocktakeCountsSerializer,
    StocktakeCreateSerializer,
    StocktakeDetailSerializer,
    StocktakeLineQuerySerializer,
    StocktakeLineSerializer,
    StocktakeQuerySerializer,
    StocktakeRejectSerializer,
    StocktakeSerializer,
)

VIEW_PERMISSION = "inventory.stocktake.view"
MANAGE_PERMISSION = "inventory.stocktake.manage"
ADJUST_PERMISSION = "inventory.stock.adjust"


def _get_stocktake(store, stocktake_id):
    stocktake = selectors.get_store_stocktake(store, stocktake_id)
    if stocktake is None:
        raise NotFound("انبارگردانی پیدا نشد.")
    return stocktake


def _detail(store, stocktake):
    context = {
        "counts": selectors.get_stocktake_counts(stocktake),
        "member_ids": stock_selectors.get_store_member_user_ids(store),
    }
    return SellerStocktakeDetailSerializer(stocktake, context=context).data


def _find_warehouse(store, warehouse_id):
    warehouse = warehouse_selectors.get_store_warehouse(store, warehouse_id)
    if warehouse is None:
        raise ValidationError(
            {"warehouse_id": ["انبار انتخاب‌شده معتبر نیست."]}
        )
    return warehouse


class StoreStocktakeListCreateView(APIView):
    """List and start stocktakes of the store's own warehouses."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[StocktakeQuerySerializer],
        responses={200: StocktakeSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        query = read_query(StocktakeQuerySerializer, request)
        stocktakes = selectors.list_store_stocktakes(
            store,
            status=query.get("status"),
            kind=query.get("kind"),
            warehouse_id=query.get("warehouse_id"),
        )
        member_ids = stock_selectors.get_store_member_user_ids(store)
        return paginate(
            request,
            stocktakes,
            SellerStocktakeSerializer,
            context={"member_ids": member_ids},
        )

    @extend_schema(
        request=StocktakeCreateSerializer,
        responses={201: StocktakeDetailSerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(request.user, pk, MANAGE_PERMISSION)
        serializer = StocktakeCreateSerializer(
            data=request.data, context={"store": store}
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = _find_warehouse(store, data["warehouse_id"])
        stocktake = services.start_stocktake(
            actor=request.user,
            warehouse=warehouse,
            kind=data["kind"],
            lines=[
                {"variant": line["variant"], "owner": store}
                for line in data.get("lines", [])
            ],
            note=data["note"],
        )
        return Response(
            _detail(store, _get_stocktake(store, stocktake.pk)),
            status=status.HTTP_201_CREATED,
        )


class StoreStocktakeDetailView(APIView):
    """Details of one stocktake, with line totals."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: StocktakeDetailSerializer})
    def get(self, request, pk, stocktake_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        return Response(_detail(store, _get_stocktake(store, stocktake_id)))


class StoreStocktakeLineListView(APIView):
    """Lines of one stocktake, paged."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[StocktakeLineQuerySerializer],
        responses={200: StocktakeLineSerializer(many=True)},
    )
    def get(self, request, pk, stocktake_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        stocktake = _get_stocktake(store, stocktake_id)
        query = read_query(StocktakeLineQuerySerializer, request)
        lines = selectors.list_stocktake_lines(
            stocktake,
            only_uncounted=query.get("only_uncounted", False),
            only_discrepancy=query.get("only_discrepancy", False),
        )
        return paginate(request, lines, StocktakeLineSerializer)


class StoreStocktakeCountsView(APIView):
    """Write counted quantities while the stocktake is in counting."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=StocktakeCountsSerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def put(self, request, pk, stocktake_id):
        store = get_store_with_permission(request.user, pk, MANAGE_PERMISSION)
        stocktake = _get_stocktake(store, stocktake_id)
        serializer = StocktakeCountsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.record_counts(
            actor=request.user,
            stocktake=stocktake,
            counts=serializer.validated_data["counts"],
        )
        return Response(_detail(store, _get_stocktake(store, stocktake.pk)))


def _run_action(
    request, pk, stocktake_id, serializer_class, action, also_require=None
):
    """Shared steps of the four status changes.

    Order: permission, 404, body (400), service, then re-read the details.
    """
    store = get_store_with_permission(request.user, pk, MANAGE_PERMISSION)
    if also_require:
        get_store_with_permission(request.user, pk, also_require)
    stocktake = _get_stocktake(store, stocktake_id)
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    action(
        actor=request.user,
        stocktake=stocktake,
        **serializer.validated_data,
    )
    return Response(_detail(store, _get_stocktake(store, stocktake.pk)))


class StoreStocktakeSubmitView(APIView):
    """Send a finished count for approval."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def post(self, request, pk, stocktake_id):
        return _run_action(
            request, pk, stocktake_id, EmptyBodySerializer,
            services.submit_stocktake,
        )


class StoreStocktakeCancelView(APIView):
    """Cancel a stocktake that is counting or submitted."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def post(self, request, pk, stocktake_id):
        return _run_action(
            request, pk, stocktake_id, EmptyBodySerializer,
            services.cancel_stocktake,
        )


class StoreStocktakeRejectView(APIView):
    """Reject a submitted stocktake with a reason."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=StocktakeRejectSerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def post(self, request, pk, stocktake_id):
        return _run_action(
            request, pk, stocktake_id, StocktakeRejectSerializer,
            services.reject_stocktake,
        )


class StoreStocktakeApplyView(APIView):
    """Write the differences of a submitted stocktake into the ledger."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=EmptyBodySerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def post(self, request, pk, stocktake_id):
        return _run_action(
            request, pk, stocktake_id, EmptyBodySerializer,
            services.apply_stocktake,
            also_require=ADJUST_PERMISSION,
        )