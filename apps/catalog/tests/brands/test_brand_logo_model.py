import shutil
import tempfile
from io import BytesIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from apps.access.factories import make_store
from apps.catalog.models import Brand, BrandRequest


def _png(name="logo.png"):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue())


class MediaTestCase(TestCase):
    """هر تست در یک پوشهٔ موقت می‌نویسد تا چیزی در media پروژه نماند."""

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media_root)
        override.enable()
        self.addCleanup(override.disable)

    def stored_path(self, field_file):
        return Path(self.media_root, field_file.name)


class BrandLogoModelTests(MediaTestCase):
    def make(self, **kwargs):
        return Brand.objects.create(name="Nike", slug="nike", **kwargs)

    def test_logo_is_empty_by_default(self):
        brand = self.make()
        brand.refresh_from_db()
        self.assertFalse(brand.logo)
        self.assertEqual(brand.logo.name, "")

    def test_logo_is_saved_under_brands_folder(self):
        brand = self.make()
        brand.logo.save("a.png", _png())
        brand.refresh_from_db()
        self.assertTrue(brand.logo.name.startswith("brands/logos/"))
        self.assertTrue(self.stored_path(brand.logo).is_file())

    def test_brand_without_logo_passes_full_clean(self):
        Brand(name="Adidas", slug="adidas").full_clean()

    def test_logo_url_is_still_kept(self):
        brand = self.make(logo_url="https://example.com/a.png")
        brand.refresh_from_db()
        self.assertEqual(brand.logo_url, "https://example.com/a.png")


class BrandRequestLogoModelTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()

    def make(self):
        return BrandRequest.objects.create(
            store=self.store, requested_by=self.owner, proposed_name="Puma"
        )

    def test_logo_is_empty_by_default(self):
        brand_request = self.make()
        brand_request.refresh_from_db()
        self.assertFalse(brand_request.logo)
        self.assertEqual(brand_request.logo.name, "")

    def test_logo_is_saved_under_request_folder(self):
        brand_request = self.make()
        brand_request.logo.save("a.png", _png())
        brand_request.refresh_from_db()
        self.assertTrue(brand_request.logo.name.startswith("brands/request-logos/"))
        self.assertTrue(self.stored_path(brand_request.logo).is_file())

    def test_request_without_logo_passes_full_clean(self):
        BrandRequest(
            store=self.store, requested_by=self.owner, proposed_name="Puma"
        ).full_clean()