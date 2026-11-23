from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.pricing.view_helpers import paginate

from . import selectors
from .seller_serializers import SellerCurrencySerializer

PRODUCT_VIEW = "products.product.view"


class StoreCurrencyListView(APIView):
    def get(self, request, store_id):
        get_store_with_permission(request.user, store_id, PRODUCT_VIEW)
        queryset = selectors.list_currencies(is_active=True)
        return paginate(request, queryset, SellerCurrencySerializer)