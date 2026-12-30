from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.catalog.common.view_helpers import _paginate, _parse_bool

from . import selectors, services
from .input_serializers import (
    PlatformDiscountCreateSerializer,
    PlatformDiscountUpdateSerializer,
)
from .serializers import PlatformDiscountSerializer

VIEW_PERMISSION = "platform.marketing.discount.view"
MANAGE_PERMISSION = "platform.marketing.discount.manage"


def _item_response(discount_id, *, status_code=status.HTTP_200_OK):
    """تخفیف را تازه از دیتابیس می‌خواند و پاسخ می‌سازد."""
    discount = selectors.get_platform_discount(discount_id)
    data = PlatformDiscountSerializer(discount).data
    return Response(data, status=status_code)


class PlatformDiscountListCreateView(APIView):
    """GET: فهرست (?target=all|product|category، ?active=true|false).
    POST: ساخت تخفیف پلتفرم.
    """

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[
            OpenApiParameter("target", str, required=False),
            OpenApiParameter("active", bool, required=False),
        ],
        responses={200: PlatformDiscountSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        queryset = selectors.list_platform_discounts(
            target=request.query_params.get("target") or None,
            active=_parse_bool(request.query_params.get("active"), "active"),
        )
        return _paginate(request, queryset, PlatformDiscountSerializer)

    @extend_schema(
        request=PlatformDiscountCreateSerializer,
        responses={201: PlatformDiscountSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = PlatformDiscountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        catalog_product = None
        if data["catalog_product"] is not None:
            catalog_product = selectors.find_catalog_product(
                data["catalog_product"]
            )
        category = None
        if data["category"] is not None:
            category = selectors.find_category(data["category"])
        discount = services.create_platform_discount(
            actor=request.user,
            target_type=data["target_type"],
            catalog_product=catalog_product,
            category=category,
            percent=data["percent"],
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
        )
        return _item_response(discount.pk, status_code=status.HTTP_201_CREATED)


class PlatformDiscountDetailView(APIView):
    """GET: جزئیات. PATCH: درصد، زمان و فعال بودن."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PlatformDiscountSerializer})
    def get(self, request, discount_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        return _item_response(discount_id)

    @extend_schema(
        request=PlatformDiscountUpdateSerializer,
        responses={200: PlatformDiscountSerializer},
    )
    def patch(self, request, discount_id):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        discount = selectors.get_platform_discount(discount_id)
        serializer = PlatformDiscountUpdateSerializer(
            data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        services.update_platform_discount(
            actor=request.user,
            discount=discount,
            **serializer.validated_data,
        )
        return _item_response(discount_id)