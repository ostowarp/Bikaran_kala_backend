from pathlib import Path

from django.urls import reverse

from apps.access.factories import make_store
from apps.catalog.brands import services
from apps.catalog.factories import client_for, items, make_staff
from apps.catalog.models import Brand
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase, _png
from apps.catalog.tests.brands.test_brand_request_logo_services import upload

VIEW = "platform.catalog.brand.view"
REQ_VIEW = "platform.catalog.brand_request.view"
REVIEW = "platform.catalog.brand_request.review"
PREFIX = "/media/"


def make_brand(name="Nike", slug="nike", with_logo=True, **kwargs):
    brand = Brand.objects.create(name=name, slug=slug, **kwargs)
    if with_logo:
        brand.logo.save("a.png", _png())
    return brand


class LogoOutputBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.admin = client_for(make_staff([VIEW, REQ_VIEW, REVIEW]))
        self.seller = client_for(self.owner)

    def make_request(self, **kwargs):
        return services.create_brand_request(
            actor=self.owner, store=self.store, proposed_name="Puma", **kwargs
        )

    def assert_url_of_stored_file(self, url, folder):
        self.assertTrue(url.startswith(PREFIX + folder))
        self.assertTrue(Path(self.media_root, url[len(PREFIX):]).is_file())


class BrandLogoOutputTests(LogoOutputBase):
    def test_admin_list_shows_logo_url(self):
        make_brand()
        response = self.admin.get(reverse("catalog-brand-list"))
        self.assertEqual(response.status_code, 200)
        row = items(response)[0]
        self.assert_url_of_stored_file(row["logo"], "brands/logos/")

    def test_admin_list_brand_without_logo_gives_null(self):
        make_brand(with_logo=False)
        response = self.admin.get(reverse("catalog-brand-list"))
        self.assertIsNone(items(response)[0]["logo"])

    def test_admin_detail_shows_logo_url(self):
        brand = make_brand()
        response = self.admin.get(reverse("catalog-brand-detail", args=[brand.pk]))
        self.assertEqual(response.status_code, 200)
        self.assert_url_of_stored_file(response.data["logo"], "brands/logos/")

    def test_seller_brand_list_shows_logo_url(self):
        make_brand()
        response = self.seller.get(reverse("seller-brand-list"))
        self.assertEqual(response.status_code, 200)
        row = items(response)[0]
        self.assert_url_of_stored_file(row["logo"], "brands/logos/")

    def test_seller_brand_list_without_logo_gives_null(self):
        make_brand(with_logo=False)
        response = self.seller.get(reverse("seller-brand-list"))
        self.assertIsNone(items(response)[0]["logo"])

    def test_old_logo_url_text_is_still_returned(self):
        make_brand(with_logo=False, logo_url="https://example.com/a.png")
        response = self.admin.get(reverse("catalog-brand-list"))
        row = items(response)[0]
        self.assertEqual(row["logo_url"], "https://example.com/a.png")
        self.assertIsNone(row["logo"])


class BrandRequestLogoOutputTests(LogoOutputBase):
    def test_admin_request_list_shows_logo_url(self):
        self.make_request(logo=upload())
        response = self.admin.get(reverse("catalog-brand-request-list"))
        self.assertEqual(response.status_code, 200)
        row = items(response)[0]
        self.assert_url_of_stored_file(row["logo"], "brands/request-logos/")

    def test_admin_request_detail_shows_logo_url(self):
        brand_request = self.make_request(logo=upload())
        url = reverse("catalog-brand-request-detail", args=[brand_request.pk])
        response = self.admin.get(url)
        self.assertEqual(response.status_code, 200)
        self.assert_url_of_stored_file(
            response.data["logo"], "brands/request-logos/"
        )

    def test_admin_request_without_logo_gives_null(self):
        self.make_request()
        response = self.admin.get(reverse("catalog-brand-request-list"))
        self.assertIsNone(items(response)[0]["logo"])

    def test_seller_request_list_shows_logo_url(self):
        self.make_request(logo=upload())
        url = reverse("store-brand-request-list", args=[self.store.pk])
        response = self.seller.get(url)
        self.assertEqual(response.status_code, 200)
        row = items(response)[0]
        self.assert_url_of_stored_file(row["logo"], "brands/request-logos/")

    def test_seller_create_response_shows_logo_url(self):
        url = reverse("store-brand-request-list", args=[self.store.pk])
        response = self.seller.post(
            url, {"proposed_name": "Nike", "logo": upload()}, format="multipart"
        )
        self.assertEqual(response.status_code, 201)
        self.assert_url_of_stored_file(
            response.data["logo"], "brands/request-logos/"
        )

    def test_approved_brand_has_its_own_logo_url(self):
        brand_request = self.make_request(logo=upload())
        url = reverse("catalog-brand-request-approve", args=[brand_request.pk])
        response = self.admin.post(url, {"slug": "puma"}, format="json")
        self.assertEqual(response.status_code, 200)
        request_logo = response.data["logo"]
        brand_url = reverse("catalog-brand-detail", args=[response.data["brand"]])
        brand_logo = self.admin.get(brand_url).data["logo"]
        self.assertNotEqual(brand_logo, request_logo)
        self.assert_url_of_stored_file(request_logo, "brands/request-logos/")
        self.assert_url_of_stored_file(brand_logo, "brands/logos/")