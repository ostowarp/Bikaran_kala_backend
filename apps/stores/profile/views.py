from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors, services
from apps.stores.exceptions import SellerRequiredError, StoreSlugAlreadyExistsError
from .serializers import StoreCreateSerializer, StoreSerializer, StoreUpdateSerializer


class StoreListCreateView(APIView):
    """فروشگاه‌های من (صاحب یا عضو) و ایجاد فروشگاه جدید (فقط فروشنده)."""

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
    """مشاهده و ویرایش یک فروشگاه. غریبه 404، عضو بدون مجوز 403."""

    @extend_schema(responses={200: StoreSerializer})
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, "store.profile.view")
        return Response(StoreSerializer(store).data)

    @extend_schema(request=StoreUpdateSerializer, responses={200: StoreSerializer})
    def patch(self, request, pk):
        store = get_store_with_permission(request.user, pk, "store.profile.update")
        serializer = StoreUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_store = services.update_store(
            actor=request.user, store=store, **serializer.validated_data
        )
        return Response(StoreSerializer(updated_store).data)
