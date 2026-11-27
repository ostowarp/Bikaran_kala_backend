from pathlib import Path

from django.urls import reverse

from apps.catalog.factories import client_for, make_staff
from apps.catalog.models import Brand
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_logo_output import make_brand
from apps.catalog.tests.brands.test_brand_request_logo_services import SVG, upload

VIEW = "platform.catalog.brand.view"
MANAGE = "platform.catalog.brand.manage"
PREFIX = "/media/"


class AdminBrandLogoApiTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.writer = client_for(make_staff([VIEW, MANAGE]))
        self.reader = client_for(make_staff([VIEW]))
        self.list_url = reverse("catalog-brand-list")

    def post(self, **extra):
        data = {"name": "Nike", "slug": "nike"}
        data.update(extra)
        return self.writer.post(self.list_url, data, format="multipart")

    def detail(self, brand):
        return reverse("catalog-brand-detail", args=[brand.pk])

    def patch(self, brand, api=None, **data):
        return (api or self.writer).patch(
            self.detail(brand), data, format="multipart"
        )

    def file_of(self, url):
        return Path(self.media_root, url[len(PREFIX):])

    def test_create_with_logo_returns_201_and_saves_file(self):
        response = self.post(logo=upload())
        self.assertEqual(response.status_code, 201)
        url = response.data["logo"]
        self.assertTrue(url.startswith(PREFIX + "brands/logos/"))
        self.assertTrue(self.file_of(url).is_file())

    def test_multipart_create_without_is_active_stays_active(self):
        response = self.post(logo=upload())
        self.assertEqual(response.status_code, 201)
        self.assertIs(response.data["is_active"], True)

    def test_json_create_without_logo_still_works(self):
        response = self.writer.post(
            self.list_url, {"name": "Nike", "slug": "nike"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["logo"])

    def test_svg_on_create_returns_400(self):
        response = self.post(logo=upload("a.svg", SVG, "image/svg+xml"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Brand.objects.count(), 0)
        self.assertFalse(Path(self.media_root, "brands").exists())

    def test_logo_sent_as_text_on_create_returns_400(self):
        response = self.post(logo="just text")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Brand.objects.count(), 0)

    def test_patch_with_logo_only_returns_new_logo_url(self):
        brand = make_brand(with_logo=False)
        response = self.patch(brand, logo=upload())
        self.assertEqual(response.status_code, 200)
        url = response.data["logo"]
        self.assertTrue(url.startswith(PREFIX + "brands/logos/"))
        self.assertTrue(self.file_of(url).is_file())

    def test_patch_with_logo_only_keeps_other_fields(self):
        brand = make_brand()
        response = self.patch(brand, logo=upload())
        self.assertEqual(response.status_code, 200)
        brand.refresh_from_db()
        self.assertEqual(brand.name, "Nike")
        self.assertEqual(brand.slug, "nike")
        self.assertIs(brand.is_active, True)
        self.assertIs(response.data["is_active"], True)

    def test_patch_replaces_logo_and_deletes_old_file_after_commit(self):
        brand = make_brand()
        old_name = brand.logo.name
        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch(brand, logo=upload())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Path(self.media_root, old_name).exists())
        self.assertTrue(self.file_of(response.data["logo"]).is_file())

    def test_patch_with_invalid_logo_keeps_old_logo(self):
        brand = make_brand()
        old_name = brand.logo.name
        response = self.patch(brand, logo=upload("a.png", b"not an image"))
        self.assertEqual(response.status_code, 400)
        brand.refresh_from_db()
        self.assertEqual(brand.logo.name, old_name)
        self.assertTrue(Path(self.media_root, old_name).is_file())

    def test_patch_with_empty_logo_file_returns_400(self):
        brand = make_brand()
        response = self.patch(brand, logo=upload("a.png", b""))
        self.assertEqual(response.status_code, 400)

    def test_patch_without_manage_permission_returns_403(self):
        brand = make_brand()
        old_name = brand.logo.name
        response = self.patch(brand, api=self.reader, logo=upload())
        self.assertEqual(response.status_code, 403)
        brand.refresh_from_db()
        self.assertEqual(brand.logo.name, old_name)

    def test_json_patch_keeps_logo(self):
        brand = make_brand()
        old_name = brand.logo.name
        response = self.writer.patch(
            self.detail(brand), {"name": "Nike2"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        brand.refresh_from_db()
        self.assertEqual(brand.logo.name, old_name)
        self.assertIsNotNone(response.data["logo"])