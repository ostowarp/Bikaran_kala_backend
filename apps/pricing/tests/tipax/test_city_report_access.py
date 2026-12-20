"""Who may read the Tipax city report, and which methods work."""

from rest_framework.test import APIClient

from apps.pricing.models import TipaxSettings

from .city_base import CityApiBase

DENIED = (401, 403)


class ReportAccessTests(CityApiBase):
    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.report_url)
        self.assertIn(response.status_code, DENIED)

    def test_member_without_permission_gets_403(self):
        self.assertEqual(self.nobody.get(self.report_url).status_code, 403)

    def test_viewer_gets_403(self):
        self.assertEqual(self.viewer.get(self.report_url).status_code, 403)

    def test_admin_gets_200(self):
        self.assertEqual(self.admin.get(self.report_url).status_code, 200)

    def test_permission_is_checked_before_the_cache(self):
        TipaxSettings.objects.filter(pk=1).update(synced_at=None)
        self.assertEqual(self.viewer.get(self.report_url).status_code, 403)

    def test_methods_that_are_not_allowed(self):
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.admin, method)(self.report_url)
                self.assertEqual(response.status_code, 405)