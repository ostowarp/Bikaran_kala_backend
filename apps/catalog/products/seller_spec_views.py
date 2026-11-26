from rest_framework.views import APIView

from . import selectors, spec_services
from .seller_views import UPDATE_PERMISSION, _detail_response, _store_for
from .spec_input_serializers import SpecsSerializer


class StoreProductSpecsView(APIView):
    """PUT: ثبت مشخصات فنی کالای پیش‌نویس یا ردشدهٔ همین فروشگاه."""

    def put(self, request, store_id, product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        product = selectors.get_product_for_store(store, product_id)
        serializer = SpecsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        spec_services.set_product_specs(
            actor=request.user,
            store=store,
            product=product,
            specs=serializer.validated_data["specs"],
        )
        product = selectors.get_product_for_store(store, product_id)
        return _detail_response(request, store, product)