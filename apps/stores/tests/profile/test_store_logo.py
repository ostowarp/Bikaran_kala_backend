import os

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase, _png
from apps.core.models import AuditLog

LOG_ACTION = "store.profile_updated"


class StoreLogoApiTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.url = f"/api/v1/stores/{self.store.id}/"

    def _upload(self, logo, **extra):
        data = {"logo": logo, **extra}
        return self.client.patch(self.url, data, format="multipart")

    def _remove(self):
        return self.client.patch(self.url, {"remove_logo": True}, format="json")

    def _log(self):
        return AuditLog.objects.filter(action=LOG_ACTION)

    def test_upload_saves_file_and_returns_url(self):
        r = self._upload(_png("my-shop.png"))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["logo"].startswith("/media/stores/logos/"))
        self.assertNotIn("my-shop", r.json()["logo"])
        self.store.refresh_from_db()
        self.assertTrue(os.path.exists(self.store.logo.path))

    def test_replace_deletes_old_file_after_commit(self):
        self._upload(_png("a.png"))
        self.store.refresh_from_db()
        old_path = self.store.logo.path
        with self.captureOnCommitCallbacks(execute=True):
            r = self._upload(_png("b.png"))
        self.assertEqual(r.status_code, 200)
        self.store.refresh_from_db()
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(self.store.logo.path))

    def test_remove_logo_deletes_file_and_clears_field(self):
        self._upload(_png())
        self.store.refresh_from_db()
        old_path = self.store.logo.path
        with self.captureOnCommitCallbacks(execute=True):
            r = self._remove()
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["logo"])
        self.store.refresh_from_db()
        self.assertFalse(self.store.logo)
        self.assertFalse(os.path.exists(old_path))

    def test_remove_without_logo_changes_nothing(self):
        r = self._remove()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._log().count(), 0)

    def test_logo_and_remove_together_is_rejected(self):
        r = self._upload(_png(), remove_logo="true")
        self.assertEqual(r.status_code, 400)
        self.store.refresh_from_db()
        self.assertFalse(self.store.logo)

    def test_non_image_file_is_rejected(self):
        fake = SimpleUploadedFile(
            "fake.png", b"this is not an image", content_type="image/png"
        )
        r = self._upload(fake)
        self.assertEqual(r.status_code, 400)
        self.store.refresh_from_db()
        self.assertFalse(self.store.logo)

    def test_oversized_file_is_rejected(self):
        big = SimpleUploadedFile(
            "big.png", b"0" * (1024 * 1024 + 1), content_type="image/png"
        )
        r = self._upload(big)
        self.assertEqual(r.status_code, 400)
        self.store.refresh_from_db()
        self.assertFalse(self.store.logo)

    def test_member_without_update_permission_gets_403(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        self.client.force_authenticate(user=member)
        r = self._upload(_png())
        self.assertEqual(r.status_code, 403)
        self.store.refresh_from_db()
        self.assertFalse(self.store.logo)

    def test_member_with_update_permission_can_upload(self):
        member, _ = add_member(self.store, {"store.profile.update"})
        self.client.force_authenticate(user=member)
        r = self._upload(_png())
        self.assertEqual(r.status_code, 200)
        self.store.refresh_from_db()
        self.assertTrue(self.store.logo)

    def test_upload_writes_log_with_logo_in_changed(self):
        self._upload(_png())
        log = self._log().get()
        self.assertEqual(log.metadata["changed"], ["logo"])
        self.assertEqual(log.actor_id, self.owner.id)

    def test_upload_with_text_fields_in_same_request(self):
        r = self._upload(_png(), description="توضیح همراه لوگو")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["description"], "توضیح همراه لوگو")
        self.assertIsNotNone(r.json()["logo"])
        log = self._log().get()
        self.assertEqual(log.metadata["changed"], ["description", "logo"])
