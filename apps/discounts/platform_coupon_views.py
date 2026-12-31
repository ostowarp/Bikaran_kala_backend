"""Platform coupon management API views."""
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from drf_spectacular.utils import OpenApiParameter, extend_schema

from apps.access.permissions import require_platform_permission
from apps.catalog.common.view_helpers import _paginate, _parse_bool

from apps.discounts.models import Coupon
from . import coupon_selectors, coupon_services
from .coupon_serializers import CouponCreateSerializer, CouponUpdateSerializer, CouponSerializer

VIEW_PERMISSION = "platform.marketing.coupon.view"
MANAGE_PERMISSION = "platform.marketing.coupon.manage"


def _item_response(coupon_id, *, status_code=status.HTTP_200_OK):
    coupon = coupon_selectors.get_platform_coupon(coupon_id)
    if coupon is None:
        raise NotFound("کوپن یافت نشد.")
    return Response(CouponSerializer(coupon).data, status=status_code)


class PlatformCouponListCreateView(APIView):
    """GET: list platform coupons. POST: create a coupon."""

    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[
            OpenApiParameter("target", str, required=False),
            OpenApiParameter("active", bool, required=False),
            OpenApiParameter("search", str, required=False),
        ],
        responses={200: CouponSerializer(many=True)},
    )
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        queryset = coupon_selectors.list_coupons(
            scope=Coupon.Scope.PLATFORM,
            target_type=request.query_params.get("target"),
            active=_parse_bool(request.query_params.get("active"), "active"),
            search=request.query_params.get("search"),
        )
        return _paginate(request, queryset, CouponSerializer)

    @extend_schema(
        request=CouponCreateSerializer,
        responses={201: CouponSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = CouponCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        target_store = target_product = target_category = None
        if data.get("target_store"):
            target_store = coupon_selectors.find_store(data["target_store"])
        if data.get("target_product"):
            target_product = coupon_selectors.find_catalog_product(data["target_product"])
        if data.get("target_category"):
            target_category = coupon_selectors.find_category(data["target_category"])

        coupon = coupon_services.create_coupon(
            actor=request.user,
            scope=Coupon.Scope.PLATFORM,
            store=None,
            target_store=target_store,
            target_product=target_product,
            target_category=target_category,
            **{k: v for k, v in data.items() if k not in ["target_store", "target_product", "target_category"]},
        )
        return _item_response(coupon.pk, status_code=status.HTTP_201_CREATED)


class PlatformCouponDetailView(APIView):
    """GET: coupon detail. PATCH: update coupon."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: CouponSerializer})
    def get(self, request, coupon_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        return _item_response(coupon_id)

    @extend_schema(
        request=CouponUpdateSerializer,
        responses={200: CouponSerializer},
    )
    def patch(self, request, coupon_id):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        coupon = coupon_selectors.get_platform_coupon(coupon_id)
        if coupon is None:
            raise NotFound("کوپن یافت نشد.")
        serializer = CouponUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        coupon_services.update_coupon(coupon, request.user, **serializer.validated_data)
        return _item_response(coupon_id)

    @extend_schema(responses={204: None})
    def delete(self, request, coupon_id):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        coupon = coupon_selectors.get_platform_coupon(coupon_id)
        if coupon is None:
            raise NotFound("کوپن یافت نشد.")
        coupon.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)