from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors
from .serializers import BusinessCategorySerializer


class BusinessCategoryListView(APIView):
    """فهرست انواع کسب‌وکار فعال، برای انتخاب در فرم پروفایل فروشگاه."""

    @extend_schema(responses={200: BusinessCategorySerializer(many=True)})
    def get(self, request):
        categories = selectors.list_active_business_categories()
        return Response(BusinessCategorySerializer(categories, many=True).data)
