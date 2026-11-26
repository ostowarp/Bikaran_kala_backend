from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import selectors, spec_services
from .spec_input_serializers import SpecsSerializer
from .views import UPDATE_PERMISSION, _detail_response


class ProductSpecsView(APIView):
    def put(self, request, product_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        serializer = SpecsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        spec_services.set_product_specs(
            actor=request.user,
            store=None,
            product=product,
            specs=serializer.validated_data["specs"],
        )
        return _detail_response(product.pk)