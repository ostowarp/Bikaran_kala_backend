"""Store coupon management API views."""
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _paginate, _parse_bool
from apps.catalog.store_products.views import PRICE_PERMISSION
from apps.catalog.products.seller_views import _store_for
from apps.access.permissions import get_store_with_permission

from apps.discounts.models import Coupon
from . import coupon_selectors, coupon_services
from .coupon_serializers import CouponCreateSerializer, CouponUpdateSerializer, CouponSerializer

VIEW_PERMISSION = "marketing.coupon.view"
MANAGE_PERMISSION = "marketing.coupon.manage"


def _item_response(store, coupon_id, *, status_code=status.HTTP_200_OK):
    coupon = coupon_selectors.get_store_coupon(store, coupon_id)
    if coupon is None:
        raise NotFound("کوپن یافت نشد.")
    return Response(CouponSerializer(coupon).data, status=status_code)


class StoreCouponListCreateView(APIView):
    """GET: list store coupons. POST: create a coupon."""

    def get(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, VIEW_PERMISSION)
        target_type = request.query_params.get("target")
        search = request.query_params.get("search")
        queryset = coupon_selectors.list_coupons(
            scope=Coupon.Scope.STORE,
            store_id=store.pk,
            target_type=target_type,
            active=_parse_bool(request.query_params.get("active"), "active"),
            search=search,
        )
        return _paginate(request, queryset, CouponSerializer)

    def post(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, MANAGE_PERMISSION)
        serializer = CouponCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        target_store = target_product = target_category = None
        if data.get("target_store"):
            target_store = store
        if data.get("target_product"):
            target_product = coupon_selectors.find_catalog_product(data["target_product"])
        if data.get("target_category"):
            target_category = coupon_selectors.find_category(data["target_category"])

        coupon = coupon_services.create_coupon(
            actor=request.user,
            scope=Coupon.Scope.STORE,
            store=store,
            target_store=target_store,
            target_product=target_product,
            target_category=target_category,
            **{k: v for k, v in data.items() if k not in ["target_store", "target_product", "target_category"]},
        )
        return _item_response(store, coupon.pk, status_code=status.HTTP_201_CREATED)


class StoreCouponDetailView(APIView):
    """GET: coupon detail. PATCH: update coupon."""

    def get(self, request, store_id, coupon_id):
        store = get_store_with_permission(request.user, store_id, VIEW_PERMISSION)
        return _item_response(store, coupon_id)

    def patch(self, request, store_id, coupon_id):
        store = get_store_with_permission(request.user, store_id, MANAGE_PERMISSION)
        coupon = coupon_selectors.get_store_coupon(store, coupon_id)
        if coupon is None:
            raise NotFound("کوپن یافت نشد.")
        serializer = CouponUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        coupon_services.update_coupon(coupon, request.user, **serializer.validated_data)
        return _item_response(store, coupon_id)

    def delete(self, request, store_id, coupon_id):
        store = get_store_with_permission(request.user, store_id, MANAGE_PERMISSION)
        coupon = coupon_selectors.get_store_coupon(store, coupon_id)
        if coupon is None:
            raise NotFound("کوپن یافت نشد.")
        coupon.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)