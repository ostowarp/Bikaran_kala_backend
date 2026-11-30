from rest_framework.response import Response

from apps.catalog.exceptions import CatalogValidationError

from . import search_selectors
from .search_serializers import MarketplaceSearchCategorySerializer
from .serializers import MarketplaceProductCardSerializer
from .store_serializers import MarketplaceStoreCardSerializer
from .views import SEARCH_MAX, MarketplacePublicView


class MarketplaceSearchView(MarketplacePublicView):
    """پیش‌نمایش جستجو: ?search=. فقط ۵ کالا و ۵ فروشگاه؛ صفحهٔ کامل لیست‌های خودشان هستند."""

    def get(self, request):
        search = (request.query_params.get("search") or "").strip()
        if len(search) > SEARCH_MAX:
            raise CatalogValidationError(
                f"عبارت جستجو حداکثر {SEARCH_MAX} نویسه می‌تواند باشد."
            )
        result = search_selectors.search_marketplace(search)
        context = {"request": request}
        return Response(
            {
                "products": {
                    "count": result["total_products"],
                    "results": MarketplaceProductCardSerializer(
                        result["products"], many=True, context=context
                    ).data,
                },
                "stores": {
                    "count": result["total_stores"],
                    "results": MarketplaceStoreCardSerializer(
                        result["stores"], many=True, context=context
                    ).data,
                },
                "categories": MarketplaceSearchCategorySerializer(
                    result["categories"], many=True
                ).data,
            }
        )
