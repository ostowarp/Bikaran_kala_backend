from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.pricing.view_helpers import paginate, parse_bool, reject_fields

from . import selectors, services
from .serializers import (
    CurrencyCreateSerializer,
    CurrencySerializer,
    CurrencyUpdateSerializer,
    ExchangeRateCreateSerializer,
    ExchangeRateSerializer,
)

CURRENCY_VIEW = "platform.pricing.currency.view"
CURRENCY_MANAGE = "platform.pricing.currency.manage"
RATE_VIEW = "platform.pricing.exchange_rate.view"
RATE_MANAGE = "platform.pricing.exchange_rate.manage"

# این فیلدها بعد از ساخت قابل تغییر نیستند.
CURRENCY_IMMUTABLE_FIELDS = ["code", "is_base"]


class CurrencyListCreateView(APIView):
    def get(self, request):
        require_platform_permission(request.user, CURRENCY_VIEW)
        is_active = parse_bool(request.query_params.get("is_active"), "is_active")
        queryset = selectors.list_currencies(is_active=is_active)
        return paginate(request, queryset, CurrencySerializer)

    def post(self, request):
        require_platform_permission(request.user, CURRENCY_MANAGE)
        serializer = CurrencyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        currency = services.create_currency(
            actor=request.user, **serializer.validated_data
        )
        return Response(
            CurrencySerializer(currency).data, status=status.HTTP_201_CREATED
        )


class CurrencyDetailView(APIView):
    def get(self, request, currency_id):
        require_platform_permission(request.user, CURRENCY_VIEW)
        currency = selectors.get_currency(currency_id)
        return Response(CurrencySerializer(currency).data)

    def patch(self, request, currency_id):
        require_platform_permission(request.user, CURRENCY_MANAGE)
        currency = selectors.get_currency(currency_id)
        reject_fields(request.data, CURRENCY_IMMUTABLE_FIELDS)
        serializer = CurrencyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        currency = services.update_currency(
            actor=request.user, currency=currency, **serializer.validated_data
        )
        return Response(CurrencySerializer(currency).data)


class ExchangeRateListCreateView(APIView):
    def get(self, request, currency_id):
        require_platform_permission(request.user, RATE_VIEW)
        currency = selectors.get_currency(currency_id)
        queryset = selectors.list_exchange_rates(currency)
        return paginate(request, queryset, ExchangeRateSerializer)

    def post(self, request, currency_id):
        require_platform_permission(request.user, RATE_MANAGE)
        currency = selectors.get_currency(currency_id)
        serializer = ExchangeRateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        exchange_rate = services.record_exchange_rate(
            actor=request.user, currency=currency, **serializer.validated_data
        )
        return Response(
            ExchangeRateSerializer(exchange_rate).data,
            status=status.HTTP_201_CREATED,
        )