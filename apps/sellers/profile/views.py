from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from apps.sellers.exceptions import (
    BankAccountRequiredError,
    InvalidSellerTransitionError,
    LegalInfoIncompleteError,
    LegalInfoLockedError,
    LegalInfoValidationError,
    SellerAlreadyExistsError,
)
from .serializers import (
    SellerLegalInfoInputSerializer,
    SellerLegalInfoSerializer,
    SellerRegisterSerializer,
    SellerSerializer,
)


def _get_own_seller_or_404(user):
    seller = selectors.get_seller_by_owner(user)
    if seller is None:
        raise NotFound("شما هنوز به‌عنوان فروشنده ثبت‌نام نکرده‌اید.")
    return seller


class SellerRegisterView(APIView):
    """ثبت‌نام فروشنده (کاربر باید لاگین باشد)."""

    @extend_schema(request=SellerRegisterSerializer, responses={201: SellerSerializer})
    def post(self, request):
        serializer = SellerRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            seller = services.register_seller(user=request.user, **serializer.validated_data)
        except SellerAlreadyExistsError:
            raise ValidationError({"seller": ["شما قبلاً به‌عنوان فروشنده ثبت‌نام کرده‌اید."]})
        return Response(SellerSerializer(seller).data, status=status.HTTP_201_CREATED)


class SellerMeView(APIView):
    """اطلاعات فروشنده‌ی کاربر فعلی."""

    @extend_schema(responses={200: SellerSerializer})
    def get(self, request):
        seller = _get_own_seller_or_404(request.user)
        return Response(SellerSerializer(seller).data)


class SellerLegalInfoView(APIView):
    """مشاهده و تکمیل اطلاعات حقوقی فروشنده."""

    @extend_schema(responses={200: SellerLegalInfoSerializer})
    def get(self, request):
        seller = _get_own_seller_or_404(request.user)
        info = selectors.get_seller_legal_info(seller)
        if info is None:
            raise NotFound("اطلاعات حقوقی هنوز ثبت نشده است.")
        return Response(SellerLegalInfoSerializer(info).data)

    @extend_schema(
        request=SellerLegalInfoInputSerializer,
        responses={200: SellerLegalInfoSerializer},
    )
    def put(self, request):
        seller = _get_own_seller_or_404(request.user)
        serializer = SellerLegalInfoInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            info = services.upsert_seller_legal_info(
                seller=seller,
                actor=request.user,
                **serializer.validated_data,
            )
        except LegalInfoValidationError as exc:
            raise ValidationError(exc.errors)
        except LegalInfoLockedError:
            raise ValidationError(
                {"status": ["در وضعیت فعلی نمی‌توان اطلاعات حقوقی را ویرایش کرد."]}
            )
        return Response(SellerLegalInfoSerializer(info).data)


class SellerSubmitReviewView(APIView):
    """ارسال پرونده‌ی فروشنده برای بررسی ادمین."""

    @extend_schema(request=None, responses={200: SellerSerializer})
    def post(self, request):
        seller = _get_own_seller_or_404(request.user)
        try:
            updated = services.submit_seller_for_review(
                seller=seller, actor=request.user
            )
        except LegalInfoIncompleteError:
            raise ValidationError(
                {"legal_info": ["ابتدا اطلاعات حقوقی را تکمیل و ذخیره کنید."]}
            )
        except BankAccountRequiredError:
            raise ValidationError(
                {"bank_account": ["ابتدا دست‌کم یک حساب بانکی اضافه کنید."]}
            )
        except InvalidSellerTransitionError:
            raise ValidationError(
                {"status": ["در وضعیت فعلی امکان ارسال برای بررسی وجود ندارد."]}
            )
        return Response(SellerSerializer(updated).data)