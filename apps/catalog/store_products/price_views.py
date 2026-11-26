from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _paginate
from apps.catalog.models import PriceKind
from apps.catalog.products.seller_views import _store_for

from . import price_selectors, price_services, selectors
from .input_serializers import StorePriceSetSerializer
from .serializers import PriceHistorySerializer
from .views import PRICE_PERMISSION, _item_response, _price_context


class StorePriceView(APIView):
    """PUT: ثبت یا تغییر یک قیمت (purchase، sale، wholesale). خروجی: کالای فروشگاه."""

    def put(self, request, store_id, store_product_id, kind):
        store = _store_for(request, store_id, PRICE_PERMISSION)
        store_product = selectors.get_store_product(store, store_product_id)
        serializer = StorePriceSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        price_services.set_price(
            actor=request.user,
            store=store,
            store_product=store_product,
            kind=kind,
            **serializer.validated_data,
        )
        return _item_response(request, store, store_product_id)


class StorePriceHistoryView(APIView):
    """GET: تاریخچهٔ قیمت (?kind=). قیمت خرید فقط برای دارندهٔ price.update."""

    def get(self, request, store_id, store_product_id):
        store = _store_for(request, store_id)
        can_see_purchase = _price_context(request, store)["can_see_purchase"]
        kind = request.query_params.get("kind") or None
        if kind == PriceKind.PURCHASE and not can_see_purchase:
            # همان بررسی مجوز، برای دادن خطای ۴۰۳ استاندارد
            _store_for(request, store_id, PRICE_PERMISSION)
        store_product = selectors.get_store_product(store, store_product_id)
        queryset = price_selectors.list_price_history(
            store,
            store_product,
            kind=kind,
            include_purchase=can_see_purchase,
        )
        return _paginate(request, queryset, PriceHistorySerializer)