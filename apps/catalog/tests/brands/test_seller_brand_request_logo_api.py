from pathlib import Path

from django.urls import reverse

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.common.images import LOGO_MAX_BYTES
from apps.catalog.factories import client_for
from apps.catalog.models import BrandRequest
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_request_logo_services import SVG, upload


class SellerBrandRequestLogoApiTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.url = reverse("store-brand-request-list", args=[self.store.pk])
        self.api = client_for(self.owner)

    def post(self, api=None, **extra):
        data = {"proposed_name": "Nike", "logo": upload()}
        data.update(extra)
        return (api or self.api).post(self.url, data, format="multipart")

    def assert_nothing_saved(self):
        self.assertEqual(BrandRequest.objects.count(), 0)
        self.assertFalse(Path(self.media_root, "brands").exists())

    def test_create_with_logo_returns_201_and_saves_file(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        saved = BrandRequest.objects.get(pk=response.data["id"])
        self.assertTrue(saved.logo.name.startswith("brands/request-logos/"))
        self.assertTrue(self.stored_path(saved.logo).is_file())

    def test_stored_file_name_is_random(self):
        response = self.post()
        saved = BrandRequest.objects.get(pk=response.data["id"])
        stem = Path(saved.logo.name).stem
        self.assertEqual(len(stem), 32)
        self.assertNotEqual(stem, "logo")

    def test_missing_logo_returns_400(self):
        response = self.api.post(
            self.url, {"proposed_name": "Nike"}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_empty_logo_file_returns_400(self):
        response = self.post(logo=upload("a.png", b""))
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_logo_sent_as_text_returns_400(self):
        response = self.post(logo="just text")
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_svg_returns_400(self):
        response = self.post(logo=upload("a.svg", SVG, "image/svg+xml"))
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_fake_image_returns_400(self):
        response = self.post(logo=upload("a.png", b"not an image"))
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_oversized_logo_returns_400(self):
        response = self.post(logo=upload("a.png", b"x" * (LOGO_MAX_BYTES + 1)))
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_json_body_with_logo_url_is_not_enough(self):
        response = self.api.post(
            self.url,
            {"proposed_name": "Nike", "logo_url": "https://example.com/a.png"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_saved()

    def test_member_without_permission_gets_403_and_nothing_saved(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = self.post(api=client_for(member))
        self.assertEqual(response.status_code, 403)
        self.assert_nothing_saved()

    def test_stranger_gets_404_and_nothing_saved(self):
        response = self.post(api=client_for(make_user()))
        self.assertEqual(response.status_code, 404)
        self.assert_nothing_saved()

    def test_member_with_create_permission_can_upload(self):
        creator, _ = add_member(self.store, {"products.product.create"})
        response = self.post(api=client_for(creator))
        self.assertEqual(response.status_code, 201)
        saved = BrandRequest.objects.get(pk=response.data["id"])
        self.assertEqual(saved.requested_by, creator)

    def test_duplicate_pending_request_returns_400_and_keeps_one_file(self):
        first = self.post()
        second = self.post()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(BrandRequest.objects.count(), 1)
        folder = Path(self.media_root, "brands", "request-logos")
        self.assertEqual(len(list(folder.iterdir())), 1)