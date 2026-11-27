from rest_framework.response import Response

from apps.catalog.common.view_helpers import _paginate
from apps.core.base_views import PublicAPIView

from . import selectors
from .serializers import (
    MarketplaceProductCardSerializer,
    MarketplaceProductDetailSerializer,
)


class MarketplaceProductListView(PublicAPIView):
    def get(self, request):
        return _paginate(
            request,
            selectors.list_marketplace_products(),
            MarketplaceProductCardSerializer,
        )


class MarketplaceProductDetailView(PublicAPIView):
    def get(self, request, product_id):
        product = selectors.get_marketplace_detail(product_id)
        return Response(MarketplaceProductDetailSerializer(product).data)