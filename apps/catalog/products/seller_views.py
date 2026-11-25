from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.catalog.common.view_helpers import _paginate
from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)

from . import selectors
from .barcode_services import normalize_barcode
from .seller_serializers import (
    SellerProductDetailSerializer,
    SellerProductSerializer,
)
from .views import _parse_int, _with_details

VIEW_PERMISSION = "products.product.view"


def _store_for(request, store_id):
    return get_store_with_permission(request.user, store_id, VIEW_PERMISSION)


def _detail_response(store, product):
    product = _with_details(product)
    data = SellerProductDetailSerializer(product, context={"store": store}).data
    return Response(data)


class StoreProductListView(APIView):
    """فهرست کالاهای قابل‌دیدن برای فروشگاه (?search=، ?brand_id=، ?category_id=)."""

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        queryset = selectors.list_products_for_store(
            store,
            brand_id=_parse_int(request.query_params.get("brand_id"), "brand_id"),
            category_id=_parse_int(
                request.query_params.get("category_id"), "category_id"
            ),
            search=request.query_params.get("search") or None,
        )
        return _paginate(
            request, queryset, SellerProductSerializer, context={"store": store}
        )


class StoreProductByBarcodeView(APIView):
    """جستجوی دقیق با بارکد (?code=). کالای نامرئی مثل نبودن است."""

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        raw_code = request.query_params.get("code")
        if raw_code is None or not raw_code.strip():
            raise CatalogValidationError("پارامتر «code» لازم است.")
        code = normalize_barcode(raw_code)
        product = selectors.find_visible_by_barcode(store, code)
        if product is None:
            raise CatalogItemNotFoundError("کالا پیدا نشد.")
        return _detail_response(store, product)


class StoreProductDetailView(APIView):
    """جزئیات یک کالای قابل‌دیدن. کالای نامرئی ⇒ ۴۰۴."""

    def get(self, request, store_id, product_id):
        store = _store_for(request, store_id)
        product = selectors.get_product_for_store(store, product_id)
        return _detail_response(store, product)