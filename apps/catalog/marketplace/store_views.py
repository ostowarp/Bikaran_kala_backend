from apps.catalog.common.view_helpers import _paginate
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.products.views import _parse_int

from . import store_selectors
from .store_serializers import MarketplaceStoreCardSerializer
from .views import SEARCH_MAX, MarketplacePublicView


class MarketplaceStoreListView(MarketplacePublicView):
    """فهرست فروشگاه‌ها با فیلتر دستهٔ فعالیت، دستهٔ کالا، برند و نام."""

    def get(self, request):
        params = request.query_params
        business_category_id = _parse_int(
            params.get("business_category_id"), "business_category_id"
        )
        sort = store_selectors.parse_store_sort(params.get("sort"))
        category_id = _parse_int(params.get("category_id"), "category_id")
        brand_id = _parse_int(params.get("brand_id"), "brand_id")
        search = (params.get("search") or "").strip()
        if len(search) > SEARCH_MAX:
            raise CatalogValidationError(
                f"عبارت جستجو حداکثر {SEARCH_MAX} نویسه می‌تواند باشد."
            )
        queryset = store_selectors.list_marketplace_stores(
            business_category_id=business_category_id,
            category_id=category_id,
            brand_id=brand_id,
            search=search or None,
            sort=sort,
        )
        return _paginate(request, queryset, MarketplaceStoreCardSerializer)
