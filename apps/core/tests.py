from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APITestCase


class HealthCheckTests(APITestCase):
    url = "/api/v1/health/"

    def test_health_returns_ok_when_database_is_up(self) -> None:
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok", "database": "up"})

    @patch("apps.core.views.is_database_available", return_value=False)
    def test_health_returns_503_when_database_is_down(self, _mock) -> None:
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json(), {"status": "error", "database": "down"})