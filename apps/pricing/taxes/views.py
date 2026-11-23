from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.pricing.view_helpers import paginate, parse_bool, reject_fields

from . import selectors, services
from .serializers import (
    TaxClassCreateSerializer,
    TaxClassSerializer,
    TaxClassUpdateSerializer,
    TaxRateCreateSerializer,
    TaxRateSerializer,
)

CLASS_VIEW = "pricing.tax_class.view"
CLASS_MANAGE = "pricing.tax_class.manage"
RATE_VIEW = "pricing.tax_rate.view"
RATE_MANAGE = "pricing.tax_rate.manage"

# این فیلدها قابل تغییر نیستند و اگر بیایند خطای واضح می‌دهیم.
TAX_CLASS_IMMUTABLE_FIELDS = ["id", "store"]


class TaxClassListCreateView(APIView):
    def get(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, CLASS_VIEW)
        include_inactive = parse_bool(
            request.query_params.get("include_inactive"), "include_inactive"
        )
        queryset = selectors.list_tax_classes(
            store,
            include_inactive=True if include_inactive is None else include_inactive,
        )
        return paginate(request, queryset, TaxClassSerializer)

    def post(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, CLASS_MANAGE)
        serializer = TaxClassCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tax_class = services.create_tax_class(
            actor=request.user, store=store, **serializer.validated_data
        )
        return Response(
            TaxClassSerializer(tax_class).data, status=status.HTTP_201_CREATED
        )


class TaxClassDetailView(APIView):
    def get(self, request, store_id, tax_class_id):
        store = get_store_with_permission(request.user, store_id, CLASS_VIEW)
        tax_class = selectors.get_store_tax_class(store, tax_class_id)
        return Response(TaxClassSerializer(tax_class).data)

    def patch(self, request, store_id, tax_class_id):
        store = get_store_with_permission(request.user, store_id, CLASS_MANAGE)
        tax_class = selectors.get_store_tax_class(store, tax_class_id)
        reject_fields(request.data, TAX_CLASS_IMMUTABLE_FIELDS)
        serializer = TaxClassUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tax_class = services.update_tax_class(
            actor=request.user, tax_class=tax_class, **serializer.validated_data
        )
        return Response(TaxClassSerializer(tax_class).data)


class TaxRateListCreateView(APIView):
    def get(self, request, store_id, tax_class_id):
        store = get_store_with_permission(request.user, store_id, RATE_VIEW)
        tax_class = selectors.get_store_tax_class(store, tax_class_id)
        queryset = selectors.list_tax_rates(tax_class)
        return paginate(request, queryset, TaxRateSerializer)

    def post(self, request, store_id, tax_class_id):
        store = get_store_with_permission(request.user, store_id, RATE_MANAGE)
        tax_class = selectors.get_store_tax_class(store, tax_class_id)
        serializer = TaxRateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tax_rate = services.record_tax_rate(
            actor=request.user, tax_class=tax_class, **serializer.validated_data
        )
        return Response(
            TaxRateSerializer(tax_rate).data, status=status.HTTP_201_CREATED
        )