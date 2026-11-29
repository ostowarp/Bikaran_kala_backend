from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.core.base_views import PublicAPIView

from . import selectors
from .serializers import PublicStoreSerializer

THROTTLE_SCOPE = "marketplace_read"


class PublicStoreDetailView(PublicAPIView):
    """صفحهٔ عمومی فروشگاه: بدون ورود، با سقف تعداد درخواست برای هر آی‌پی."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE

    @extend_schema(responses={200: PublicStoreSerializer})
    def get(self, request, slug):
        store = selectors.get_public_store_by_slug(slug)
        if store is None:
            raise NotFound("فروشگاه پیدا نشد.")
        return Response(PublicStoreSerializer(store).data)
