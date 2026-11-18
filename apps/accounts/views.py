from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.core.base_views import PublicAPIView
from apps.core.serializers import ErrorResponseSerializer

from . import services
from .serializers import (
    AuthResponseSerializer,
    LoginSerializer,
    RefreshInputSerializer,
    RegisterSerializer,
    UserSerializer,
)

AUTH_TAG = ["Auth"]


class RegisterView(PublicAPIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_register"

    @extend_schema(
        summary="ثبت‌نام مشتری",
        tags=AUTH_TAG,
        request=RegisterSerializer,
        responses={201: AuthResponseSerializer, 400: ErrorResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.register_customer(**serializer.validated_data)
        body = {"user": UserSerializer(user).data, **services.issue_tokens(user)}
        return Response(body, status=status.HTTP_201_CREATED)


class LoginView(PublicAPIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_login"

    @extend_schema(
        summary="ورود با موبایل یا ایمیل",
        tags=AUTH_TAG,
        request=LoginSerializer,
        responses={
            200: AuthResponseSerializer,
            401: ErrorResponseSerializer,
            429: ErrorResponseSerializer,
        },
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.authenticate_user(
            request,
            serializer.validated_data["identifier"],
            serializer.validated_data["password"],
        )
        body = {"user": UserSerializer(user).data, **services.issue_tokens(user)}
        return Response(body)


@extend_schema_view(post=extend_schema(summary="تازه‌سازی توکن", tags=AUTH_TAG))
class RefreshView(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_refresh"


class LogoutView(PublicAPIView):
    """خود Refresh Token مدرک هویت است؛ پس نیازی به Access Token معتبر نیست."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_refresh"

    @extend_schema(
        summary="خروج (باطل‌کردن Refresh Token)",
        tags=AUTH_TAG,
        request=RefreshInputSerializer,
        responses={204: None, 400: ErrorResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = RefreshInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError:
            pass  # توکن قبلاً باطل یا منقضی بوده؛ نتیجه برای کاربر همان خروج است
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """پروفایل کاربر واردشده. مجوز پیش‌فرض (IsAuthenticated) اعمال می‌شود."""

    @extend_schema(summary="پروفایل من", tags=AUTH_TAG, responses=UserSerializer)
    def get(self, request: Request) -> Response:
        return Response(UserSerializer(request.user).data)

    @extend_schema(
        summary="ویرایش نام و نام خانوادگی",
        tags=AUTH_TAG,
        request=UserSerializer,
        responses=UserSerializer,
    )
    def patch(self, request: Request) -> Response:
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)