"""Platform admin API of stocktakes: read side."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.inventory.stock.view_helpers import paginate, read_query

from . import selectors, services
from .serializers import (
    AdminStocktakeCreateSerializer,
    AdminStocktakeQuerySerializer,
    StocktakeCountsSerializer,
    StocktakeDetailSerializer,
    StocktakeLineQuerySerializer,
    StocktakeLineSerializer,
    StocktakeSerializer,
)

VIEW_PERMISSION = "platform.inventory.stock.view"
ADJUST_PERMISSION = "platform.inventory.stock.adjust"


class AdminStocktakeListView(APIView):
    """All stocktakes of central and store warehouses."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[AdminStocktakeQuerySerializer],
        responses={200: StocktakeSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        query = read_query(AdminStocktakeQuerySerializer, request)
        stocktakes = selectors.list_all_stocktakes(
            store=query.get("store"),
            platform=bool(query.get("central")),
            status=query.get("status"),
            kind=query.get("kind"),
            warehouse_id=query.get("warehouse_id"),
        )
        return paginate(request, stocktakes, StocktakeSerializer)

    @extend_schema(
        request=AdminStocktakeCreateSerializer,
        responses={201: StocktakeDetailSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, ADJUST_PERMISSION)
        serializer = AdminStocktakeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = data["warehouse"]
        stocktake = services.start_stocktake(
            actor=request.user,
            warehouse=warehouse,
            kind=data["kind"],
            lines=[
                {
                    "variant": line["variant"],
                    "owner": _line_owner(line, warehouse),
                }
                for line in data.get("lines", [])
            ],
            note=data["note"],
        )
        return Response(
            _detail_data(_get_stocktake(stocktake.pk)),
            status=status.HTTP_201_CREATED,
        )


def _get_stocktake(stocktake_id):
    stocktake = selectors.get_stocktake(stocktake_id)
    if stocktake is None:
        raise NotFound("انبارگردانی پیدا نشد.")
    return stocktake


def _line_owner(line, warehouse):
    """Empty owner: the platform (central) or the warehouse's seller."""
    owner = line.get("owner_store")
    return owner if owner is not None else warehouse.store


def _detail_data(stocktake):
    context = {"counts": selectors.get_stocktake_counts(stocktake)}
    return StocktakeDetailSerializer(stocktake, context=context).data


class AdminStocktakeDetailView(APIView):
    """Details of one stocktake of any warehouse, with line totals."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: StocktakeDetailSerializer})
    def get(self, request, stocktake_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        stocktake = _get_stocktake(stocktake_id)
        context = {"counts": selectors.get_stocktake_counts(stocktake)}
        return Response(
            StocktakeDetailSerializer(stocktake, context=context).data
        )


class AdminStocktakeLineListView(APIView):
    """Lines of one stocktake, paged."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[StocktakeLineQuerySerializer],
        responses={200: StocktakeLineSerializer(many=True)},
    )
    def get(self, request, stocktake_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        stocktake = _get_stocktake(stocktake_id)
        query = read_query(StocktakeLineQuerySerializer, request)
        lines = selectors.list_stocktake_lines(
            stocktake,
            only_uncounted=query.get("only_uncounted", False),
            only_discrepancy=query.get("only_discrepancy", False),
        )
        return paginate(request, lines, StocktakeLineSerializer)


class AdminStocktakeCountsView(APIView):
    """Write counted quantities of any stocktake while it is counting."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=StocktakeCountsSerializer,
        responses={200: StocktakeDetailSerializer},
    )
    def put(self, request, stocktake_id):
        require_platform_permission(request.user, ADJUST_PERMISSION)
        stocktake = _get_stocktake(stocktake_id)
        serializer = StocktakeCountsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.record_counts(
            actor=request.user,
            stocktake=stocktake,
            counts=serializer.validated_data["counts"],
        )
        return Response(_detail_data(_get_stocktake(stocktake.pk)))