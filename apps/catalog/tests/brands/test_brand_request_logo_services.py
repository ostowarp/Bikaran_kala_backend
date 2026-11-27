from io import BytesIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.access.factories import make_store, make_user
from apps.catalog.brands import services
from apps.catalog.common.images import LOGO_MAX_BYTES
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import BrandRequest
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"></svg>'


def png_bytes(size=(8, 8), color="red"):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def upload(name="logo.png", content=None, content_type="image/png"):
    if content is None:
        content = png_bytes()
    return SimpleUploadedFile(name, content, content_type=content_type)


class LogoTestBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.admin = make_user()

    def make_request(self, name="Puma", **kwargs):
        return services.create_brand_request(
            actor=self.owner,
            store=self.store,
            proposed_name=name,
            **kwargs,
        )


class CreateRequestLogoTests(LogoTestBase):
    def test_logo_is_saved_under_request_folder(self):
        brand_request = self.make_request(logo=upload())
        brand_request.refresh_from_db()
        self.assertTrue(brand_request.logo.name.startswith("brands/request-logos/"))
        self.assertTrue(self.stored_path(brand_request.logo).is_file())

    def test_stored_name_is_random_and_keeps_extension(self):
        brand_request = self.make_request(logo=upload("logo.png"))
        brand_request.refresh_from_db()
        stem = Path(brand_request.logo.name).stem
        self.assertEqual(len(stem), 32)
        self.assertNotEqual(stem, "logo")
        self.assertTrue(brand_request.logo.name.endswith(".png"))

    def test_request_without_logo_is_allowed_in_service(self):
        brand_request = self.make_request()
        brand_request.refresh_from_db()
        self.assertFalse(brand_request.logo)

    def test_svg_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.make_request(logo=upload("a.svg", SVG, "image/svg+xml"))
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_fake_image_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.make_request(logo=upload("a.png", b"not an image"))
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_oversized_file_is_rejected(self):
        big = upload("a.png", b"x" * (LOGO_MAX_BYTES + 1))
        with self.assertRaises(CatalogValidationError):
            self.make_request(logo=big)
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_empty_file_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.make_request(logo=upload("a.png", b""))
        self.assertEqual(BrandRequest.objects.count(), 0)


class ApproveRequestLogoTests(LogoTestBase):
    def approve(self, brand_request):
        services.approve_brand_request(
            actor=self.admin, brand_request=brand_request, slug="puma"
        )
        brand_request.refresh_from_db()
        return brand_request.brand

    def test_brand_gets_logo_under_brand_folder(self):
        brand_request = self.make_request(logo=upload())
        brand = self.approve(brand_request)
        self.assertTrue(brand.logo)
        self.assertTrue(brand.logo.name.startswith("brands/logos/"))
        self.assertTrue(self.stored_path(brand.logo).is_file())

    def test_brand_logo_is_a_separate_file(self):
        brand_request = self.make_request(logo=upload())
        brand = self.approve(brand_request)
        self.assertNotEqual(brand.logo.name, brand_request.logo.name)
        self.assertTrue(self.stored_path(brand.logo).is_file())
        self.assertTrue(self.stored_path(brand_request.logo).is_file())

    def test_copy_has_the_same_content(self):
        brand_request = self.make_request(logo=upload())
        brand = self.approve(brand_request)
        self.assertEqual(
            self.stored_path(brand.logo).read_bytes(),
            self.stored_path(brand_request.logo).read_bytes(),
        )

    def test_copy_keeps_the_extension(self):
        brand_request = self.make_request(logo=upload())
        brand = self.approve(brand_request)
        self.assertEqual(Path(brand.logo.name).suffix, ".png")
        self.assertEqual(Path(brand_request.logo.name).suffix, ".png")

    def test_request_without_logo_gives_brand_without_logo(self):
        brand_request = self.make_request()
        brand = self.approve(brand_request)
        self.assertFalse(brand.logo)

    def test_deleting_brand_file_keeps_request_file(self):
        brand_request = self.make_request(logo=upload())
        brand = self.approve(brand_request)
        brand.logo.delete(save=False)
        self.assertTrue(self.stored_path(brand_request.logo).is_file())