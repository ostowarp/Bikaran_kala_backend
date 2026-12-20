"""Who may use the Tipax admin API, and which methods and bodies."""

from rest_framework.test import APIClient

from apps.pricing.models import TipaxSettings

from .api_base import ApiTestBase, good_body

DENIED = (401, 403)


class AccessTests(ApiTestBase):
    def codes(self, client):
        """Status of GET and PUT of the settings and POST of the sync."""
        body = good_body()
        return (
            client.get(self.settings_url).status_code,
            client.put(self.settings_url, body, format="json").status_code,
            client.post(self.sync_url, {}, format="json").status_code,
        )

    def test_anonymous_is_rejected(self):
        for code in self.codes(APIClient()):
            self.assertIn(code, DENIED)

    def test_member_without_permission_gets_403(self):
        self.assertEqual(self.codes(self.nobody), (403, 403, 403))

    def test_viewer_can_read_but_not_write(self):
        self.assertEqual(self.codes(self.viewer), (200, 403, 403))
        self.assertEqual(TipaxSettings.objects.count(), 0)

    def test_manage_includes_view(self):
        response = self.admin.get(self.settings_url)
        self.assertEqual(response.status_code, 200)

    def test_methods_that_are_not_allowed(self):
        cases = (
            (self.settings_url, ("patch", "delete")),
            (self.sync_url, ("get", "put", "patch", "delete")),
        )
        for url, methods in cases:
            for method in methods:
                with self.subTest(url=url, method=method):
                    response = getattr(self.admin, method)(url)
                    self.assertEqual(response.status_code, 405)

    def test_multipart_gets_415(self):
        url = self.settings_url
        put = self.admin.put(url, good_body(), format="multipart")
        post = self.admin.post(self.sync_url, {"a": "b"}, format="multipart")
        self.assertEqual(put.status_code, 415)
        self.assertEqual(post.status_code, 415)