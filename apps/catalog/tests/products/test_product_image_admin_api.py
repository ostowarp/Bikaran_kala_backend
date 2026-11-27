from pathlib import Path

from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.catalog.factories import (
    client_for,
    make_product,
    make_staff,
    make_variant,
)
from apps.catalog.models import CatalogProduct, ProductImage
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_request_logo_services import SVG, upload
from apps.catalog.tests.products.test_api_read import VIEW
from apps.catalog.tests.products.test_product_image_model import make_image

Status = CatalogProduct.Status
UPDATE = "platform.catalog.product.update"
IMAGE_KEYS = {"id", "variant_id", "image", "is_main", "sort_order"}


def create_url(product):
    return reverse("catalog-product-image-create", args=[product.pk])


def detail_url(image):
    return reverse("catalog-image-detail", args=[image.pk])


def main_url(image):
    return reverse("catalog-image-main", args=[image.pk])


class ImageApiBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.api = client_for(make_staff([UPDATE]))
        self.product = make_product(status=Status.DRAFT)

    def post_image(self, product=None, **data):
        payload = {"image": upload()}
        payload.update(data)
        return self.api.post(
            create_url(product or self.product), payload, format="multipart"
        )

    def count(self):
        return ProductImage.objects.count()


class AddImageApiTests(ImageApiBase):
    def test_create_returns_201_and_fields(self):
        response = self.post_image()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), IMAGE_KEYS)
        row = ProductImage.objects.get()
        self.assertEqual(response.data["id"], row.pk)
        self.assertIsNone(response.data["variant_id"])
        self.assertTrue(response.data["is_main"])
        self.assertEqual(response.data["sort_order"], 0)

    def test_image_address_is_relative_media_path(self):
        response = self.post_image()
        address = response.data["image"]
        self.assertTrue(address.startswith("/media/products/images/"))
        self.assertTrue(address.endswith(".png"))

    def test_first_image_is_main_second_is_not(self):
        first = self.post_image()
        second = self.post_image()
        self.assertTrue(first.data["is_main"])
        self.assertFalse(second.data["is_main"])
        self.assertEqual(second.data["sort_order"], 1)

    def test_image_for_variant(self):
        variant = make_variant(self.product)
        response = self.post_image(variant_id=variant.pk)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["variant_id"], variant.pk)
        self.assertEqual(ProductImage.objects.get().variant_id, variant.pk)

    def test_variant_of_other_product_rejected_400(self):
        other = make_product()
        variant = make_variant(other)
        response = self.post_image(variant_id=variant.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_unknown_variant_404(self):
        response = self.post_image(variant_id=999999)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.count(), 0)

    def test_unknown_product_404(self):
        url = reverse("catalog-product-image-create", args=[999999])
        response = self.api.post(url, {"image": upload()}, format="multipart")
        self.assertEqual(response.status_code, 404)

    def test_missing_file_400(self):
        response = self.api.post(create_url(self.product), {}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_invalid_file_400(self):
        bad = upload(name="a.png", content=SVG, content_type="image/png")
        response = self.post_image(image=bad)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_unknown_field_400(self):
        response = self.post_image(color="red")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_variant_id_zero_400(self):
        response = self.post_image(variant_id=0)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_eleventh_image_400(self):
        for index in range(10):
            make_image(self.product, is_main=(index == 0))
        response = self.post_image()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 10)

    def test_approved_product_allowed_for_admin(self):
        product = make_product(status=Status.APPROVED)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ProductImage.objects.get().product_id, product.pk)


class DeleteImageApiTests(ImageApiBase):
    def test_delete_returns_204_and_removes_row(self):
        created = self.post_image()
        image = ProductImage.objects.get(pk=created.data["id"])
        response = self.api.delete(detail_url(image))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.count(), 0)

    def test_delete_removes_file(self):
        created = self.post_image()
        image = ProductImage.objects.get(pk=created.data["id"])
        path = Path(self.media_root, image.image.name)
        self.assertTrue(path.exists())
        with self.captureOnCommitCallbacks(execute=True):
            response = self.api.delete(detail_url(image))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(path.exists())

    def test_delete_main_promotes_other(self):
        first = self.post_image()
        second = self.post_image()
        image = ProductImage.objects.get(pk=first.data["id"])
        self.api.delete(detail_url(image))
        remaining = ProductImage.objects.get(pk=second.data["id"])
        self.assertTrue(remaining.is_main)

    def test_unknown_image_404(self):
        url = reverse("catalog-image-detail", args=[999999])
        self.assertEqual(self.api.delete(url).status_code, 404)


class SetMainApiTests(ImageApiBase):
    def test_set_main_returns_200_and_fields(self):
        self.post_image()
        second = self.post_image()
        image = ProductImage.objects.get(pk=second.data["id"])
        response = self.api.post(main_url(image))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), IMAGE_KEYS)
        self.assertTrue(response.data["is_main"])

    def test_previous_main_is_unset(self):
        first = self.post_image()
        second = self.post_image()
        image = ProductImage.objects.get(pk=second.data["id"])
        self.api.post(main_url(image))
        old = ProductImage.objects.get(pk=first.data["id"])
        self.assertFalse(old.is_main)
        mains = ProductImage.objects.filter(product=self.product, is_main=True)
        self.assertEqual(mains.count(), 1)

    def test_already_main_is_ok(self):
        first = self.post_image()
        image = ProductImage.objects.get(pk=first.data["id"])
        response = self.api.post(main_url(image))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_main"])

    def test_unknown_image_404(self):
        url = reverse("catalog-image-main", args=[999999])
        self.assertEqual(self.api.post(url).status_code, 404)


class PermissionTests(ImageApiBase):
    def setUp(self):
        super().setUp()
        self.image = make_image(self.product, is_main=True)

    def responses_for(self, api):
        return [
            api.post(
                create_url(self.product), {"image": upload()}, format="multipart"
            ),
            api.delete(detail_url(self.image)),
            api.post(main_url(self.image)),
        ]

    def check_denied(self, api, expected):
        for response in self.responses_for(api):
            self.assertEqual(response.status_code, expected)
        self.assertEqual(self.count(), 1)

    def test_anonymous_gets_401(self):
        self.check_denied(APIClient(), 401)

    def test_view_only_staff_gets_403(self):
        self.check_denied(client_for(make_staff([VIEW])), 403)

    def test_ordinary_user_gets_403(self):
        self.check_denied(client_for(make_user()), 403)


class DetailImagesTests(ImageApiBase):
    def setUp(self):
        super().setUp()
        self.reader = client_for(make_staff([VIEW]))
        self.url = reverse("catalog-product-detail", args=[self.product.pk])

    def test_detail_has_empty_images_list(self):
        response = self.reader.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["images"], [])

    def test_detail_images_in_upload_order(self):
        ids = [self.post_image().data["id"] for _ in range(3)]
        response = self.reader.get(self.url)
        images = response.data["images"]
        self.assertEqual([item["id"] for item in images], ids)
        self.assertEqual([item["sort_order"] for item in images], [0, 1, 2])

    def test_detail_shows_main_flag(self):
        self.post_image()
        self.post_image()
        images = self.reader.get(self.url).data["images"]
        self.assertEqual([item["is_main"] for item in images], [True, False])
        self.assertEqual(set(images[0]), IMAGE_KEYS)