from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_store_permission
from apps.access.permissions import get_store_with_permission
from apps.catalog.common.view_helpers import _paginate
from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)

from . import selectors, services
from .barcode_services import normalize_barcode
from .seller_input_serializers import (
    SellerProductCreateSerializer,
    SellerProductUpdateSerializer,
)
from .seller_serializers import (
    SellerProductDetailSerializer,
    SellerProductSerializer,
)
from .views import _parse_int, _with_details

VIEW_PERMISSION = "products.product.view"
CREATE_PERMISSION = "products.product.create"
UPDATE_PERMISSION = "products.product.update"


def _store_for(request, store_id, permission=VIEW_PERMISSION):
    return get_store_with_permission(request.user, store_id, permission)


def _context(request, store):
    """context مشترک serializerها؛ مجوز update فقط یک بار سنجیده می‌شود."""
    return {
        "store": store,
        "can_update": bool(
            has_store_permission(request.user, store, UPDATE_PERMISSION)
        ),
    }


def _detail_response(request, store, product, *, status_code=status.HTTP_200_OK):
    product = _with_details(product)
    data = SellerProductDetailSerializer(
        product, context=_context(request, store)
    ).data
    return Response(data, status=status_code)


class StoreProductListView(APIView):
    """GET: فهرست کالاهای قابل‌دیدن (?search=، ?brand_id=، ?category_id=).
    POST: ساخت کالای پیش‌نویس برای این فروشگاه.
    """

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
            request,
            queryset,
            SellerProductSerializer,
            context=_context(request, store),
        )

    def post(self, request, store_id):
        store = _store_for(request, store_id, CREATE_PERMISSION)
        serializer = SellerProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = services.create_product(
            actor=request.user, store=store, **serializer.validated_data
        )
        product = selectors.get_product_for_store(store, created.pk)
        return _detail_response(
            request, store, product, status_code=status.HTTP_201_CREATED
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
        return _detail_response(request, store, product)


class StoreProductDetailView(APIView):
    """GET: جزئیات کالای قابل‌دیدن (نامرئی ⇒ ۴۰۴).
    PATCH: ویرایش کالای پیش‌نویس یا ردشدهٔ همین فروشگاه.
    """

    def get(self, request, store_id, product_id):
        store = _store_for(request, store_id)
        product = selectors.get_product_for_store(store, product_id)
        return _detail_response(request, store, product)

    def patch(self, request, store_id, product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        product = selectors.get_product_for_store(store, product_id)
        serializer = SellerProductUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.update_product(
            actor=request.user,
            store=store,
            product=product,
            **serializer.validated_data,
        )
        product = selectors.get_product_for_store(store, product_id)
        return _detail_response(request, store, product)