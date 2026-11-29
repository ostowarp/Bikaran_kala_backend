from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.catalog.common.view_helpers import _paginate
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.products.views import _parse_int
from apps.core.base_views import PublicAPIView

from . import ordering, selectors
from .serializers import (
    AttributeFilterOptionSerializer,
    BrandFilterOptionSerializer,
    MarketplaceProductCardSerializer,
    MarketplaceProductDetailSerializer,
)

SEARCH_MAX = 100


MAX_OPTION_IDS = 50

THROTTLE_SCOPE = "marketplace_read"


class MarketplacePublicView(PublicAPIView):
    """پایهٔ سه endpoint بازارگاه: عمومی، با سقف تعداد درخواست برای هر آی‌پی."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE


def _parse_id_list(value, name):
    """'12,15' ⇒ [12, 15]. خالی ⇒ None. غیرعددی یا بیش از حد مجاز ⇒ ۴۰۰."""
    if value is None:
        return None
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if len(parts) > MAX_OPTION_IDS:
        raise CatalogValidationError(
            f"حداکثر {MAX_OPTION_IDS} مورد در {name} مجاز است."
        )
    ids = []
    for part in parts:
        if not (part.isascii() and part.isdigit()):
            raise CatalogValidationError(
                f"{name} باید فهرست عددهای جداشده با ویرگول باشد."
            )
        ids.append(int(part))
    return ids or None


class MarketplaceProductListView(MarketplacePublicView):
    """فهرست کالاها. فیلترها: ?category_id= (با زیرشاخه‌ها)، ?brand_id=، ?search=."""

    def get(self, request):
        params = request.query_params
        category_id = _parse_int(params.get("category_id"), "category_id")
        brand_id = _parse_int(params.get("brand_id"), "brand_id")
        option_ids = _parse_id_list(params.get("options"), "options")
        sort = ordering.parse_sort(params.get("sort"))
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
        queryset = selectors.filter_by_options(queryset, option_ids)
        queryset = ordering.apply_listing_order(queryset, sort)
        return _paginate(request, queryset, MarketplaceProductCardSerializer)


class MarketplaceProductDetailView(MarketplacePublicView):
    def get(self, request, product_id):
        product = selectors.get_marketplace_detail(product_id)
        return Response(MarketplaceProductDetailSerializer(product).data)


class MarketplaceFilterOptionsView(MarketplacePublicView):
    """گزینه‌های فیلتر. ?category_id= (با زیرشاخه‌ها) فقط گزینه‌های همان دسته را می‌دهد."""

    def get(self, request):
        category_id = _parse_int(
            request.query_params.get("category_id"), "category_id"
        )
        category_ids = None
        if category_id is not None:
            category_ids = selectors.category_with_descendant_ids(category_id)
        brands = selectors.list_marketplace_brand_options(category_ids=category_ids)
        attributes = selectors.list_marketplace_attribute_options(
            category_id=category_id
        )
        return Response(
            {
                "brands": BrandFilterOptionSerializer(
                    brands, many=True, context={"request": request}
                ).data,
                "attributes": AttributeFilterOptionSerializer(
                    attributes, many=True
                ).data,
            }
        )