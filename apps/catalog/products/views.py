from django.db import transaction
from django.db.models import prefetch_related_objects
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.catalog.common.view_helpers import _check, _paginate, _parse_bool
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import CatalogProduct

from . import selectors, services, spec_services
from .input_serializers import ProductCreateSerializer, ProductUpdateSerializer
from .serializers import ProductDetailSerializer, ProductSerializer

PRODUCT = "product"
CREATE_PERMISSION = "platform.catalog.product.create"
UPDATE_PERMISSION = "platform.catalog.product.update"
MODERATE_PERMISSION = "platform.catalog.product.moderate"


def _parse_int(value, name):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        raise CatalogValidationError(f"مقدار «{name}» باید عدد باشد.")


def _parse_status(value):
    if value is None or value == "":
        return None
    if value not in CatalogProduct.Status.values:
        raise CatalogValidationError("مقدار «status» معتبر نیست.")
    return value


def _with_details(product):
    prefetch_related_objects(
        [product],
        "variants__option_values__attribute",
        "variants__option_values__option",
        "spec_values",
        "barcodes",
        "images",
        "variants__variant_barcodes__barcode",
    )
    return product


def _detail_response(product_id, *, status_code=status.HTTP_200_OK):
    """کالا را تازه از دیتابیس می‌خواند تا وضعیت جدید در پاسخ باشد."""
    product = _with_details(selectors.get_product_for_admin(product_id))
    return Response(ProductDetailSerializer(product).data, status=status_code)


class ProductListCreateView(APIView):
    def get(self, request):
        _check(request, PRODUCT, write=False)
        queryset = selectors.list_products_for_admin(
            status=_parse_status(request.query_params.get("status")),
            brand_id=_parse_int(request.query_params.get("brand_id"), "brand_id"),
            category_id=_parse_int(
                request.query_params.get("category_id"), "category_id"
            ),
            is_active=_parse_bool(request.query_params.get("is_active"), "is_active"),
            search=request.query_params.get("search") or None,
        )
        return _paginate(request, queryset, ProductSerializer)

    def post(self, request):
        require_platform_permission(request.user, CREATE_PERMISSION)
        serializer = ProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        wants_approval = data.pop("status") == CatalogProduct.Status.APPROVED
        if wants_approval:
            require_platform_permission(request.user, MODERATE_PERMISSION)
        with transaction.atomic():
            product = services.create_product(
                actor=request.user, store=None, **data
            )
            if wants_approval:
                spec_services.approve_product(actor=request.user, product=product)
        return _detail_response(product.pk, status_code=status.HTTP_201_CREATED)


class ProductDetailView(APIView):
    def get(self, request, product_id):
        _check(request, PRODUCT, write=False)
        return _detail_response(product_id)

    def patch(self, request, product_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        serializer = ProductUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "is_active" in changes:
            require_platform_permission(request.user, MODERATE_PERMISSION)
        services.update_product(
            actor=request.user, store=None, product=product, **changes
        )
        return _detail_response(product_id)


class ProductApproveView(APIView):
    def post(self, request, product_id):
        require_platform_permission(request.user, MODERATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        spec_services.approve_product(actor=request.user, product=product)
        return _detail_response(product_id)