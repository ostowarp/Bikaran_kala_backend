from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _paginate, _parse_bool
from apps.catalog.products.seller_views import _store_for
from apps.catalog.store_products.views import PRICE_PERMISSION

from . import selectors, services, target_selectors
from .input_serializers import DiscountCreateSerializer, DiscountUpdateSerializer
from .serializers import DiscountSerializer


def _item_response(store, discount_id, *, status_code=status.HTTP_200_OK):
    """تخفیف را تازه از دیتابیس می‌خواند و پاسخ می‌سازد."""
    discount = selectors.get_store_discount(store, discount_id)
    return Response(DiscountSerializer(discount).data, status=status_code)


class DiscountListCreateView(APIView):
    """GET: فهرست تخفیف‌های فروشگاه (?target=product|category، ?active=true|false).
    POST: ساخت تخفیف (مجوز تغییر قیمت).
    """

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        queryset = selectors.list_store_discounts(
            store,
            target=request.query_params.get("target") or None,
            active=_parse_bool(request.query_params.get("active"), "active"),
        )
        return _paginate(request, queryset, DiscountSerializer)

    def post(self, request, store_id):
        store = _store_for(request, store_id, PRICE_PERMISSION)
        serializer = DiscountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        store_product = None
        if data["store_product"] is not None:
            store_product = target_selectors.find_store_product(
                store, data["store_product"]
            )
        store_category = None
        if data["store_category"] is not None:
            store_category = target_selectors.find_store_category(
                store, data["store_category"]
            )
        discount = services.create_discount(
            actor=request.user,
            store=store,
            store_product=store_product,
            store_category=store_category,
            percent=data["percent"],
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
            channel=data["channel"],
        )
        return _item_response(
            store, discount.pk, status_code=status.HTTP_201_CREATED
        )


class DiscountDetailView(APIView):
    """GET: جزئیات. PATCH: درصد، زمان، کانال و فعال بودن (مجوز تغییر قیمت)."""

    def get(self, request, store_id, discount_id):
        store = _store_for(request, store_id)
        return _item_response(store, discount_id)

    def patch(self, request, store_id, discount_id):
        store = _store_for(request, store_id, PRICE_PERMISSION)
        discount = selectors.get_store_discount(store, discount_id)
        serializer = DiscountUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.update_discount(
            actor=request.user,
            store=store,
            discount=discount,
            **serializer.validated_data,
        )
        return _item_response(store, discount_id)