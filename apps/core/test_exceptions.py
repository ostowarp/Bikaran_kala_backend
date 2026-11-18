from django.http import Http404
from django.test import override_settings
from django.urls import path
from rest_framework import exceptions
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APITestCase
from rest_framework.views import APIView


def _raising_view(exc: Exception):
    """یک view می‌سازد که GET آن همیشه exc را پرتاب می‌کند."""

    class _View(APIView):
        authentication_classes: list = []
        permission_classes = [AllowAny]

        def get(self, request: Request) -> Response:
            raise exc

    return _View.as_view()


urlpatterns = [
    path(
        "validation/",
        _raising_view(
            exceptions.ValidationError({"phone_number": ["شماره نامعتبر است."]})
        ),
    ),
    path("validation-list/", _raising_view(exceptions.ValidationError(["خطای کلی"]))),
    path("not-found/", _raising_view(exceptions.NotFound())),
    path("django-404/", _raising_view(Http404("x"))),
    path("forbidden/", _raising_view(exceptions.PermissionDenied())),
    path(
        "forbidden-custom/",
        _raising_view(exceptions.PermissionDenied("پیام اختصاصی")),
    ),
    path("throttled/", _raising_view(exceptions.Throttled(wait=5))),
    path("crash/", _raising_view(RuntimeError("secret-internal-detail"))),
]


@override_settings(ROOT_URLCONF="apps.core.test_exceptions")
class ApiExceptionHandlerTests(APITestCase):
    def test_validation_error_with_fields(self) -> None:
        response = self.client.get("/validation/")

        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "validation_error")
        self.assertEqual(error["details"], {"phone_number": ["شماره نامعتبر است."]})

    def test_validation_error_list_becomes_non_field_errors(self) -> None:
        response = self.client.get("/validation-list/")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"]["details"], {"non_field_errors": ["خطای کلی"]}
        )

    def test_not_found(self) -> None:
        response = self.client.get("/not-found/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "not_found")

    def test_django_http404_uses_same_format(self) -> None:
        response = self.client.get("/django-404/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "not_found")

    def test_permission_denied(self) -> None:
        response = self.client.get("/forbidden/")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "permission_denied")
        self.assertEqual(response.json()["error"]["details"], {})

    def test_custom_message_is_kept(self) -> None:
        response = self.client.get("/forbidden-custom/")

        self.assertEqual(response.json()["error"]["message"], "پیام اختصاصی")

    def test_method_not_allowed(self) -> None:
        response = self.client.post("/not-found/")

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"]["code"], "method_not_allowed")

    def test_throttled_keeps_retry_after(self) -> None:
        response = self.client.get("/throttled/")

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "throttled")
        self.assertEqual(response.json()["error"]["details"], {"retry_after_seconds": 5})
        self.assertEqual(response["Retry-After"], "5")

    def test_unhandled_exception_hides_internal_details(self) -> None:
        with self.assertLogs("apps.core.exceptions", level="ERROR"):
            response = self.client.get("/crash/")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"]["code"], "server_error")
        self.assertNotIn("secret-internal-detail", response.content.decode())