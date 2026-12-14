"""Platform admin API for shipping rates."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.pricing.view_helpers import paginate, parse_bool, reject_fields

from . import selectors, services
from .serializers import (
    ShippingRateCreateSerializer,
    ShippingRateSerializer,
    ShippingRateUpdateSerializer,
)

VIEW_PERMISSION = "platform.settings.setting.view"
MANAGE_PERMISSION = "platform.settings.shipping.manage"

# The place of a rate cannot change after it is created.
IMMUTABLE_FIELDS = list(services.LOCATION_FIELDS)


class ShippingRateListCreateView(APIView):
    """List shipping rates and add a new one."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[OpenApiParameter("is_active", bool, required=False)],
        responses={200: ShippingRateSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        is_active = parse_bool(
            request.query_params.get("is_active"), "is_active"
        )
        rows = selectors.list_shipping_rates(is_active=is_active)
        return paginate(request, rows, ShippingRateSerializer)

    @extend_schema(
        request=ShippingRateCreateSerializer,
        responses={201: ShippingRateSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = ShippingRateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rate = services.create_shipping_rate(
            actor=request.user, **serializer.validated_data
        )
        return Response(
            ShippingRateSerializer(rate).data, status=status.HTTP_201_CREATED
        )


class ShippingRateDetailView(APIView):
    """Read one rate, or change its amount or active flag."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: ShippingRateSerializer})
    def get(self, request, rate_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        rate = selectors.get_shipping_rate(rate_id)
        return Response(ShippingRateSerializer(rate).data)

    @extend_schema(
        request=ShippingRateUpdateSerializer,
        responses={200: ShippingRateSerializer},
    )
    def patch(self, request, rate_id):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        rate = selectors.get_shipping_rate(rate_id)
        reject_fields(request.data, IMMUTABLE_FIELDS)
        serializer = ShippingRateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rate = services.update_shipping_rate(
            actor=request.user, rate=rate, **serializer.validated_data
        )
        return Response(ShippingRateSerializer(rate).data)