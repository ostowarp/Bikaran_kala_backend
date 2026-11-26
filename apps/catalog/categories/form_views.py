from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.products.seller_views import _store_for
from apps.catalog.products.services import _check_category

from .form_selectors import get_category_form
from .form_serializers import CategoryFormSerializer
from .selectors import get_category


class StoreCategoryFormView(APIView):
    """GET: فرم دسته برای فروشنده (مشخصات و ویژگی‌های تنوع).

    دستهٔ ناموجود ⇒ ۴۰۴. دستهٔ غیرفعال یا دارای زیردسته ⇒ ۴۰۰ (همان قاعدهٔ ساخت کالا).
    """

    def get(self, request, store_id, category_id):
        _store_for(request, store_id)
        category = get_category(category_id)
        _check_category(category)
        form = get_category_form(category)
        return Response(CategoryFormSerializer(form).data)