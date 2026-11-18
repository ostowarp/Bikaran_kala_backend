from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import HealthSerializer
from .services import is_database_available


class HealthCheckView(APIView):
    """بررسی سلامت سرور و دیتابیس. نیاز به ورود ندارد."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="بررسی سلامت سیستم",
        tags=["Core"],
        responses={200: HealthSerializer, 503: HealthSerializer},
    )
    def get(self, request: Request) -> Response:
        db_ok = is_database_available()
        payload = {
            "status": "ok" if db_ok else "error",
            "database": "up" if db_ok else "down",
        }
        http_status = (
            status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(payload, status=http_status)