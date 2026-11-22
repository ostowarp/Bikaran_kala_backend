from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.catalog.common.view_helpers import _paginate

from . import selectors, services
from .serializers import (
    BrandSerializer,
    SellerBrandRequestCreateSerializer,
    SellerBrandRequestSerializer,
)


class SellerBrandListView(APIView):
    """فهرست برندهای فعال برای هر کاربر واردشده، با جستجوی نام (?search=)."""

    def get(self, request):
        search = (request.query_params.get("search") or "").strip()
        queryset = selectors.list_brands(is_active=True, search=search)
        return _paginate(request, queryset, BrandSerializer)


class StoreBrandRequestListCreateView(APIView):
    """درخواست‌های برند یک فروشگاه: فهرست (product.view) و ثبت (product.create)."""

    def get(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "products.product.view"
        )
        queryset = selectors.list_brand_requests(store_id=store.pk)
        return _paginate(request, queryset, SellerBrandRequestSerializer)

    def post(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "products.product.create"
        )
        serializer = SellerBrandRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        brand_request = services.create_brand_request(
            actor=request.user, store=store, **serializer.validated_data
        )
        return Response(
            SellerBrandRequestSerializer(brand_request).data,
            status=status.HTTP_201_CREATED,
        )