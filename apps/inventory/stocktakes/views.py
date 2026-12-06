"""Seller API of stocktakes: list, start, count, details and lines."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.inventory.warehouses import selectors as warehouse_selectors

from . import selectors, services
from .serializers import (
    StocktakeCountsSerializer,
    StocktakeCreateSerializer,
    StocktakeDetailSerializer,
    StocktakeLineQuerySerializer,
    StocktakeLineSerializer,
    StocktakeQuerySerializer,
    StocktakeSerializer,
)

VIEW_PERMISSION = "inventory.stocktake.view"
MANAGE_PERMISSION = "inventory.stocktake.manage"


def _get_stocktake(store, stocktake_id):
    stocktake = selectors.get_store_stocktake(store, stocktake_id)
    if stocktake is None:
        raise NotFound("انبارگردانی پیدا نشد.")
    return stocktake


def _detail(stocktake):
    counts = selectors.get_stocktake_counts(stocktake)
    return StocktakeDetailSerializer(stocktake, context={"counts": counts}).data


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
        return paginate(request, stocktakes, StocktakeSerializer)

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
            _detail(_get_stocktake(store, stocktake.pk)),
            status=status.HTTP_201_CREATED,
        )


class StoreStocktakeDetailView(APIView):
    """Details of one stocktake, with line totals."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: StocktakeDetailSerializer})
    def get(self, request, pk, stocktake_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        return Response(_detail(_get_stocktake(store, stocktake_id)))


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
        return Response(_detail(_get_stocktake(store, stocktake.pk)))