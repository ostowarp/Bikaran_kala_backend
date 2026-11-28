from rest_framework.response import Response

from apps.catalog.common.view_helpers import _paginate
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.products.views import _parse_int
from apps.core.base_views import PublicAPIView

from . import selectors
from .serializers import (
    BrandFilterOptionSerializer,
    MarketplaceProductCardSerializer,
    MarketplaceProductDetailSerializer,
)

SEARCH_MAX = 100


class MarketplaceProductListView(PublicAPIView):
    """فهرست کالاها. فیلترها: ?category_id= (با زیرشاخه‌ها)، ?brand_id=، ?search=."""

    def get(self, request):
        params = request.query_params
        category_id = _parse_int(params.get("category_id"), "category_id")
        brand_id = _parse_int(params.get("brand_id"), "brand_id")
        search = (params.get("search") or "").strip()
        if len(search) > SEARCH_MAX:
            raise CatalogValidationError(
                f"عبارت جستجو حداکثر {SEARCH_MAX} نویسه می‌تواند باشد."
            )
        category_ids = None
        if category_id is not None:
            category_ids = selectors.category_with_descendant_ids(category_id)
        queryset = selectors.list_marketplace_products(
            category_ids=category_ids, brand_id=brand_id, search=search or None
        )
        return _paginate(request, queryset, MarketplaceProductCardSerializer)


class MarketplaceProductDetailView(PublicAPIView):
    def get(self, request, product_id):
        product = selectors.get_marketplace_detail(product_id)
        return Response(MarketplaceProductDetailSerializer(product).data)


class MarketplaceFilterOptionsView(PublicAPIView):
    """گزینه‌های فیلتر. ?category_id= (با زیرشاخه‌ها) فقط گزینه‌های همان دسته را می‌دهد."""

    def get(self, request):
        category_id = _parse_int(
            request.query_params.get("category_id"), "category_id"
        )
        category_ids = None
        if category_id is not None:
            category_ids = selectors.category_with_descendant_ids(category_id)
        brands = selectors.list_marketplace_brand_options(category_ids=category_ids)
        return Response(
            {
                "brands": BrandFilterOptionSerializer(
                    brands, many=True, context={"request": request}
                ).data
            }
        )