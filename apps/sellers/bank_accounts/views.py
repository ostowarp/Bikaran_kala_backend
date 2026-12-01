from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.sellers.profile import selectors as profile_selectors

from . import selectors, services
from .serializers import (
    SellerBankAccountCreateSerializer,
    SellerBankAccountSerializer,
)


def _get_own_seller_or_404(user):
    seller = profile_selectors.get_seller_by_owner(user)
    if seller is None:
        raise NotFound("شما هنوز به‌عنوان فروشنده ثبت‌نام نکرده‌اید.")
    return seller


def _get_own_account_or_404(user, account_id):
    seller = _get_own_seller_or_404(user)
    account = selectors.get_bank_account(seller, account_id)
    if account is None:
        raise NotFound("حساب بانکی پیدا نشد.")
    return account


class SellerBankAccountListCreateView(APIView):
    """فهرست حساب‌های بانکی فروشنده و افزودن حساب تازه."""

    @extend_schema(responses={200: SellerBankAccountSerializer(many=True)})
    def get(self, request):
        seller = _get_own_seller_or_404(request.user)
        accounts = selectors.list_bank_accounts(seller)
        return Response(SellerBankAccountSerializer(accounts, many=True).data)

    @extend_schema(
        request=SellerBankAccountCreateSerializer,
        responses={201: SellerBankAccountSerializer},
    )
    def post(self, request):
        seller = _get_own_seller_or_404(request.user)
        serializer = SellerBankAccountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = services.add_bank_account(
            actor=request.user, seller=seller, **serializer.validated_data
        )
        return Response(
            SellerBankAccountSerializer(account).data,
            status=status.HTTP_201_CREATED,
        )


class SellerBankAccountDetailView(APIView):
    """حذف حساب بانکی."""

    @extend_schema(responses={204: None})
    def delete(self, request, account_id):
        account = _get_own_account_or_404(request.user, account_id)
        services.delete_bank_account(actor=request.user, account=account)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SellerBankAccountDefaultView(APIView):
    """این حساب را پیش‌فرض می‌کند."""

    @extend_schema(request=None, responses={200: SellerBankAccountSerializer})
    def post(self, request, account_id):
        account = _get_own_account_or_404(request.user, account_id)
        account = services.set_default_bank_account(
            actor=request.user, account=account
        )
        return Response(SellerBankAccountSerializer(account).data)