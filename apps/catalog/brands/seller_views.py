from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _paginate

from . import selectors
from .serializers import BrandSerializer


class SellerBrandListView(APIView):
    """فهرست برندهای فعال برای هر کاربر واردشده، با جستجوی نام (?search=)."""

    def get(self, request):
        search = (request.query_params.get("search") or "").strip()
        queryset = selectors.list_brands(is_active=True, search=search)
        return _paginate(request, queryset, BrandSerializer)