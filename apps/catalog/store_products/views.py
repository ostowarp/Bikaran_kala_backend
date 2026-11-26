from django.db.models import prefetch_related_objects
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_store_permission
from apps.catalog.common.view_helpers import _paginate, _parse_bool
from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)
from apps.catalog.products.barcode_services import normalize_barcode
from apps.catalog.products.seller_views import (
    CREATE_PERMISSION,
    UPDATE_PERMISSION,
    _store_for,
)

from . import selectors, services
from .input_serializers import (
    StoreProductCreateSerializer,
    StoreProductUpdateSerializer,
)
from .serializers import LookupProductSerializer, StoreProductSerializer

PRICE_PERMISSION = "products.product.price.update"


def _read_code(request):
    raw_code = request.query_params.get("code")
    if raw_code is None or not raw_code.strip():
        raise CatalogValidationError("پارامتر «code» لازم است.")
    return normalize_barcode(raw_code)


def _price_context(request, store):
    """قیمت خرید فقط برای دارندهٔ مجوز تغییر قیمت نمایش داده می‌شود."""
    return {
        "can_see_purchase": bool(
            has_store_permission(request.user, store, PRICE_PERMISSION)
        )
    }


def _item_response(request, store, store_product_id, *, status_code=status.HTTP_200_OK):
    """کالای فروشگاه را تازه از دیتابیس می‌خواند و پاسخ می‌سازد."""
    store_product = selectors.get_store_product(store, store_product_id)
    data = StoreProductSerializer(
        store_product, context=_price_context(request, store)
    ).data
    return Response(data, status=status_code)


class StoreProductListCreateView(APIView):
    """GET: فهرست کالاهای همین فروشگاه (?search=، ?is_active=).
    POST: افزودن یک واریانت کاتالوگ به فروشگاه.
    """

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        queryset = selectors.list_store_products(
            store,
            search=request.query_params.get("search") or None,
            is_active=_parse_bool(request.query_params.get("is_active"), "is_active"),
        )
        return _paginate(
            request,
            queryset,
            StoreProductSerializer,
            context=_price_context(request, store),
        )

    def post(self, request, store_id):
        store = _store_for(request, store_id, CREATE_PERMISSION)
        serializer = StoreProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        raw_code = data["barcode"]
        code = normalize_barcode(raw_code) if raw_code is not None else None
        variant = selectors.get_addable_variant(store, data["variant_id"], code)
        created = services.add_store_product(
            actor=request.user, store=store, variant=variant, sku=data["sku"]
        )
        return _item_response(
            request, store, created.pk, status_code=status.HTTP_201_CREATED
        )


class StoreProductScanView(APIView):
    """مرحلهٔ ۱ اسکن POS (?code=): فقط کالاهای خود فروشگاه. خالی یعنی در فروشگاه نیست."""

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        code = _read_code(request)
        queryset = selectors.find_store_products_by_barcode(store, code)
        return _paginate(
            request,
            queryset,
            StoreProductSerializer,
            context=_price_context(request, store),
        )


class StoreProductItemView(APIView):
    """GET: جزئیات. PATCH: ویرایش sku و is_active (فروشگاه دیگر ⇒ ۴۰۴)."""

    def get(self, request, store_id, store_product_id):
        store = _store_for(request, store_id)
        return _item_response(request, store, store_product_id)

    def patch(self, request, store_id, store_product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        store_product = selectors.get_store_product(store, store_product_id)
        serializer = StoreProductUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.update_store_product(
            actor=request.user,
            store=store,
            store_product=store_product,
            **serializer.validated_data,
        )
        return _item_response(request, store, store_product_id)


class CatalogLookupView(APIView):
    """مرحلهٔ ۲ اسکن POS (?code=): جستجوی یک‌باره در کل پلتفرم.

    فقط اطلاعات پایه برمی‌گردد و چیزی ساخته نمی‌شود.
    """

    def get(self, request, store_id):
        store = _store_for(request, store_id, CREATE_PERMISSION)
        code = _read_code(request)
        found = selectors.lookup_platform_by_barcode(code)
        if found is None:
            raise CatalogItemNotFoundError("کالایی با این بارکد پیدا نشد.")
        product, variants = found
        prefetch_related_objects([product], "spec_values")
        context = {
            "variants": variants,
            "added_ids": selectors.added_variant_ids(
                store, [variant.pk for variant in variants]
            ),
        }
        return Response(LookupProductSerializer(product, context=context).data)