from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.tests.brands.test_brand_logo_model import _png
from apps.core.models import AuditLog
from apps.stores.stamp.services import STAMP_REMOVED, STAMP_UPDATED
from apps.stores.tests.base import PrivateMediaTestCase


class StoreStampApiTests(PrivateMediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.detail_url = f"/api/v1/stores/{self.store.id}/"
        self.url = f"{self.detail_url}stamp/"

    def _upload(self, stamp=None):
        data = {"stamp": stamp if stamp is not None else _png("my-stamp.png")}
        return self.client.put(self.url, data, format="multipart")

    def _download(self):
        return self.client.get(self.url)

    def _remove(self):
        return self.client.delete(self.url)

    def _body(self, response):
        return b"".join(response.streaming_content)

    def _stamp(self):
        self.store.refresh_from_db()
        return self.store.stamp

    def test_download_before_upload_returns_404(self):
        self.assertEqual(self._download().status_code, 404)

    def test_upload_saves_private_file(self):
        r = self._upload()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"has_stamp": True})
        stamp = self._stamp()
        self.assertTrue(stamp.name.startswith("stores/stamps/"))
        self.assertNotIn("my-stamp", stamp.name)
        self.assertTrue(self.private_path(stamp).is_file())

    def test_download_returns_the_saved_image(self):
        png = _png("a.png")
        self._upload(png)
        r = self._download()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertEqual(self._body(r), png.file.getvalue())

    def test_upload_does_not_write_public_media(self):
        self._upload()
        self.assertEqual(list(Path(self.media_root).rglob("*")), [])

    def test_replacing_stamp_deletes_the_old_file(self):
        self._upload(_png("a.png"))
        old_path = self.private_path(self._stamp())
        with self.captureOnCommitCallbacks(execute=True):
            r = self._upload(_png("b.png"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(old_path.exists())
        self.assertTrue(self.private_path(self._stamp()).is_file())

    def test_invalid_file_is_rejected(self):
        bad = SimpleUploadedFile("note.png", b"not an image", content_type="image/png")
        r = self._upload(bad)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self._stamp())

    def test_empty_file_is_rejected(self):
        empty = SimpleUploadedFile("a.png", b"", content_type="image/png")
        self.assertEqual(self._upload(empty).status_code, 400)

    def test_remove_deletes_file_and_clears_field(self):
        self._upload()
        old_path = self.private_path(self._stamp())
        with self.captureOnCommitCallbacks(execute=True):
            r = self._remove()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"has_stamp": False})
        self.assertFalse(self._stamp())
        self.assertFalse(old_path.exists())

    def test_remove_without_stamp_returns_404(self):
        self.assertEqual(self._remove().status_code, 404)

    def test_member_without_settings_permission_is_forbidden(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        self.client.force_authenticate(user=member)
        self.assertEqual(self._download().status_code, 403)
        self.assertEqual(self._upload().status_code, 403)
        self.assertEqual(self._remove().status_code, 403)

    def test_stranger_gets_404(self):
        self.client.force_authenticate(user=make_user())
        self.assertEqual(self._download().status_code, 404)
        self.assertEqual(self._upload().status_code, 404)

    def test_upload_writes_audit_log(self):
        self._upload()
        log = AuditLog.objects.get(action=STAMP_UPDATED)
        self.assertEqual(log.store_id, self.store.id)
        self.assertEqual(log.actor_id, self.owner.id)

    def test_remove_writes_audit_log(self):
        self._upload()
        with self.captureOnCommitCallbacks(execute=True):
            self._remove()
        self.assertTrue(AuditLog.objects.filter(action=STAMP_REMOVED).exists())

    def test_stamp_is_not_exposed_in_store_api(self):
        self._upload()
        r = self.client.get(self.detail_url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("stamp", r.json())
