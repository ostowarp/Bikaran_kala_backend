"""Read-only report: which places match a Tipax city."""

from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.pricing.view_helpers import paginate

from . import city_selectors
from .city_report_serializers import (
    TipaxCityReportQuerySerializer,
    TipaxCityReportRowSerializer,
)
from .settings_views import MANAGE_PERMISSION


class TipaxCityReportView(APIView):
    """List stores and warehouses with the Tipax city they match."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[TipaxCityReportQuerySerializer],
        responses={200: TipaxCityReportRowSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        query = TipaxCityReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = city_selectors.build_city_report(**query.validated_data)
        return paginate(request, rows, TipaxCityReportRowSerializer)