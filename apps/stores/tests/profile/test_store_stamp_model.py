import os
from pathlib import Path

from django.conf import settings

from apps.access.factories import make_store
from apps.catalog.tests.brands.test_brand_logo_model import _png
from apps.stores.storage import PrivateMediaStorage
from apps.stores.tests.base import PrivateMediaTestCase


class StoreStampModelTests(PrivateMediaTestCase):
    def setUp(self):
        super().setUp()
        _, self.store = make_store()

    def test_stamp_is_empty_by_default(self):
        self.store.refresh_from_db()
        self.assertFalse(self.store.stamp)

    def test_stamp_is_saved_in_private_folder(self):
        self.store.stamp.save("a.png", _png())
        self.store.refresh_from_db()
        self.assertTrue(self.store.stamp.name.startswith("stores/stamps/"))
        self.assertTrue(self.private_path(self.store.stamp).is_file())

    def test_stamp_is_not_written_to_public_media(self):
        self.store.stamp.save("a.png", _png())
        self.assertEqual(list(Path(self.media_root).rglob("*")), [])

    def test_stamp_has_no_public_url(self):
        self.store.stamp.save("a.png", _png())
        with self.assertRaises(ValueError):
            self.store.stamp.url


class PrivateMediaStorageTests(PrivateMediaTestCase):
    def test_location_follows_the_setting(self):
        self.assertEqual(
            PrivateMediaStorage().location, os.path.abspath(self.private_root)
        )

    def test_location_is_not_media_root(self):
        self.assertNotEqual(
            PrivateMediaStorage().location, os.path.abspath(settings.MEDIA_ROOT)
        )

    def test_url_is_not_available(self):
        with self.assertRaises(ValueError):
            PrivateMediaStorage().url("a.png")
