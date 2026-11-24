from django.db.models import prefetch_related_objects
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _check, _paginate, _parse_bool
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import CatalogProduct

from . import selectors
from .serializers import ProductDetailSerializer, ProductSerializer

PRODUCT = "product"


def _parse_int(value, name):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        raise CatalogValidationError(f"مقدار «{name}» باید عدد باشد.") from None


def _parse_status(value):
    if not value:
        return None
    if value not in CatalogProduct.Status.values:
        raise CatalogValidationError("وضعیت کالا نامعتبر است.")
    return value


def _with_details(product):
    """واریانت‌ها، مقدارهای تنوع، مشخصات و بارکدها را یک‌جا می‌آورد."""
    prefetch_related_objects(
        [product], "variants__option_values", "spec_values", "barcodes"
    )
    return product


class ProductListCreateView(APIView):
    def get(self, request):
        _check(request, PRODUCT, write=False)
        params = request.query_params
        queryset = selectors.list_products_for_admin(
            status=_parse_status(params.get("status")),
            brand_id=_parse_int(params.get("brand_id"), "brand_id"),
            category_id=_parse_int(params.get("category_id"), "category_id"),
            is_active=_parse_bool(params.get("is_active"), "is_active"),
            search=params.get("search"),
        )
        return _paginate(request, queryset, ProductSerializer)


class ProductDetailView(APIView):
    def get(self, request, product_id):
        _check(request, PRODUCT, write=False)
        product = _with_details(selectors.get_product_for_admin(product_id))
        return Response(ProductDetailSerializer(product).data)