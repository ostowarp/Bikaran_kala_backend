from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.catalog import services
from apps.catalog.common.view_helpers import _check, _paginate, _parse_bool
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import BrandRequest

from . import selectors
from .serializers import (
    BrandCreateSerializer,
    BrandRequestApproveSerializer,
    BrandRequestRejectSerializer,
    BrandRequestSerializer,
    BrandSerializer,
    BrandUpdateSerializer,
)

BRAND = "brand"
BRAND_REQUEST = "brand_request"


def _check_review(request):
    require_platform_permission(
        request.user, "platform.catalog.brand_request.review"
    )


def _parse_int(value, name):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        raise CatalogValidationError(f"مقدار «{name}» باید عدد باشد.")


# ---------- برند ----------


class BrandListCreateView(APIView):
    def get(self, request):
        _check(request, BRAND, write=False)
        is_active = _parse_bool(request.query_params.get("is_active"), "is_active")
        return _paginate(
            request, selectors.list_brands(is_active=is_active), BrandSerializer
        )

    def post(self, request):
        _check(request, BRAND, write=True)
        serializer = BrandCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        brand = services.create_brand(actor=request.user, **serializer.validated_data)
        return Response(BrandSerializer(brand).data, status=status.HTTP_201_CREATED)


class BrandDetailView(APIView):
    def get(self, request, brand_id):
        _check(request, BRAND, write=False)
        return Response(BrandSerializer(selectors.get_brand(brand_id)).data)

    def patch(self, request, brand_id):
        _check(request, BRAND, write=True)
        brand = selectors.get_brand(brand_id)
        serializer = BrandUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        brand = services.update_brand(
            actor=request.user, brand=brand, **serializer.validated_data
        )
        return Response(BrandSerializer(brand).data)


# ---------- درخواست برند ----------


class BrandRequestListView(APIView):
    def get(self, request):
        _check(request, BRAND_REQUEST, write=False)
        status_value = request.query_params.get("status") or None
        if status_value and status_value not in BrandRequest.Status.values:
            raise CatalogValidationError("مقدار «status» معتبر نیست.")
        store_id = _parse_int(request.query_params.get("store_id"), "store_id")
        queryset = selectors.list_brand_requests(
            status=status_value, store_id=store_id
        )
        return _paginate(request, queryset, BrandRequestSerializer)


class BrandRequestDetailView(APIView):
    def get(self, request, request_id):
        _check(request, BRAND_REQUEST, write=False)
        item = selectors.get_brand_request(request_id)
        return Response(BrandRequestSerializer(item).data)


class BrandRequestApproveView(APIView):
    def post(self, request, request_id):
        _check_review(request)
        item = selectors.get_brand_request(request_id)
        serializer = BrandRequestApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = services.approve_brand_request(
            actor=request.user, brand_request=item, **serializer.validated_data
        )
        return Response(BrandRequestSerializer(item).data)


class BrandRequestRejectView(APIView):
    def post(self, request, request_id):
        _check_review(request)
        item = selectors.get_brand_request(request_id)
        serializer = BrandRequestRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = services.reject_brand_request(
            actor=request.user, brand_request=item, **serializer.validated_data
        )
        return Response(BrandRequestSerializer(item).data)
