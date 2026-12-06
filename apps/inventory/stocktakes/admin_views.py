"""Platform admin API of stocktakes: read side."""

from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.inventory.stock.view_helpers import paginate, read_query

from . import selectors
from .serializers import AdminStocktakeQuerySerializer, StocktakeSerializer

VIEW_PERMISSION = "platform.inventory.stock.view"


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