"""Seller API of stocktakes: list, details and lines."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query

from . import selectors
from .serializers import (
    StocktakeDetailSerializer,
    StocktakeLineQuerySerializer,
    StocktakeLineSerializer,
    StocktakeQuerySerializer,
    StocktakeSerializer,
)

VIEW_PERMISSION = "inventory.stocktake.view"


def _get_stocktake(store, stocktake_id):
    stocktake = selectors.get_store_stocktake(store, stocktake_id)
    if stocktake is None:
        raise NotFound("انبارگردانی پیدا نشد.")
    return stocktake


def _detail(stocktake):
    counts = selectors.get_stocktake_counts(stocktake)
    return StocktakeDetailSerializer(stocktake, context={"counts": counts}).data


class StoreStocktakeListCreateView(APIView):
    """List stocktakes of the store's own warehouses."""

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