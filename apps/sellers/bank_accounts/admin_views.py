from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.sellers.platform_admin import selectors as seller_selectors

from . import selectors
from .admin_serializers import AdminSellerBankAccountSerializer

VIEW_PERMISSION = "platform.sellers.seller.view"


class AdminSellerBankAccountListView(APIView):
    """فهرست حساب‌های بانکی یک فروشنده برای مدیر پلتفرم (فقط دیدن)."""

    @extend_schema(responses={200: AdminSellerBankAccountSerializer(many=True)})
    def get(self, request, seller_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        if seller_selectors.get_seller_by_id(seller_id) is None:
            raise NotFound("فروشنده پیدا نشد.")
        accounts = selectors.list_bank_accounts_for_admin(seller_id)
        return Response(AdminSellerBankAccountSerializer(accounts, many=True).data)