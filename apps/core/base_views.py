from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.views import APIView


class PublicAPIView(APIView):
    """endpoint باز برای همه (ورود، ثبت‌نام و ...).

    authentication_classes خالی است تا توکن قدیمی یا خراب در هدر، جلوی ورود
    را نگیرد. متد get_authenticate_header لازم است، چون DRF بدون آن خطای
    ۴۰۱ را به ۴۰۳ تبدیل می‌کند.
    """

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request: Request) -> str:
        return 'Bearer realm="api"'