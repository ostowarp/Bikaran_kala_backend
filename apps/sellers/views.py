from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from .exceptions import SellerAlreadyExistsError
from .serializers import SellerRegisterSerializer, SellerSerializer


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
        seller = selectors.get_seller_by_owner(request.user)
        if seller is None:
            raise NotFound("شما هنوز به‌عنوان فروشنده ثبت‌نام نکرده‌اید.")
        return Response(SellerSerializer(seller).data)