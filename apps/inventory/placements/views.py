"""Seller API for where the units of one stock row lie in the warehouse."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors
from .serializers import PlacementSummarySerializer

VIEW_PERMISSION = "inventory.stock.view"


def _get_item_or_404(store, stock_item_id):
    item = selectors.get_store_stock_item(store, stock_item_id)
    if item is None:
        raise NotFound("موجودی پیدا نشد.")
    return item


class StorePlacementListView(APIView):
    """Where the units of one stock row of the store are placed."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PlacementSummarySerializer})
    def get(self, request, pk, stock_item_id):
        store = get_store_with_permission(request.user, pk, VIEW_PERMISSION)
        item = _get_item_or_404(store, stock_item_id)
        summary = selectors.placement_summary(item)
        return Response(PlacementSummarySerializer(summary).data)