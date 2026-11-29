import shutil
import tempfile
from pathlib import Path

from django.test import override_settings

from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase


class PrivateMediaTestCase(MediaTestCase):
    """علاوه بر media، پوشهٔ فایل‌های خصوصی هم موقت می‌شود."""

    def setUp(self):
        super().setUp()
        self.private_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.private_root, ignore_errors=True)
        override = override_settings(PRIVATE_MEDIA_ROOT=self.private_root)
        override.enable()
        self.addCleanup(override.disable)

    def private_path(self, field_file):
        return Path(self.private_root, field_file.name)
