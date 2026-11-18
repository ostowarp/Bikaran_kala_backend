from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from .exceptions import SellerRequiredError, StoreSlugAlreadyExistsError
from .serializers import StoreCreateSerializer, StoreSerializer, StoreUpdateSerializer


class StoreListCreateView(APIView):
    """لیست فروشگاه‌های من و ایجاد فروشگاه جدید."""

    @extend_schema(responses={200: StoreSerializer(many=True)})
    def get(self, request):
        stores = selectors.get_stores_for_user(request.user)
        return Response(StoreSerializer(stores, many=True).data)

    @extend_schema(request=StoreCreateSerializer, responses={201: StoreSerializer})
    def post(self, request):
        serializer = StoreCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            store = services.create_store(
                user=request.user,
                **serializer.validated_data,
            )
        except SellerRequiredError:
            raise PermissionDenied("برای ساخت فروشگاه ابتدا باید به عنوان فروشنده ثبت‌نام کنید.")
        except StoreSlugAlreadyExistsError:
            raise ValidationError({"slug": ["این شناسه آدرس (Slug) تکراری است. لطفاً شناسه دیگری انتخاب کنید."]})

        return Response(StoreSerializer(store).data, status=status.HTTP_201_CREATED)


class StoreDetailView(APIView):
    """مشاهده و ویرایش اطلاعات یک فروشگاه مشخص."""

    def _get_store(self, user, pk):
        store = selectors.get_store_by_id_for_user(user=user, store_id=pk)
        if not store:
            # امنیت Anti-IDOR: اگر فروشگاه مال این کاربر نباشد، خطای 404 می‌دهیم!
            raise NotFound("فروشگاه مورد نظر یافت نشد.")
        return store

    @extend_schema(responses={200: StoreSerializer})
    def get(self, request, pk):
        store = self._get_store(request.user, pk)
        return Response(StoreSerializer(store).data)

    @extend_schema(request=StoreUpdateSerializer, responses={200: StoreSerializer})
    def patch(self, request, pk):
        store = self._get_store(request.user, pk)
        serializer = StoreUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        updated_store = services.update_store(store=store, **serializer.validated_data)
        return Response(StoreSerializer(updated_store).data)