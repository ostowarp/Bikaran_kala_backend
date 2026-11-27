from pathlib import Path

from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import client_for, make_product, make_variant
from apps.catalog.models import CatalogProduct, ProductImage
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_request_logo_services import upload
from apps.catalog.tests.products.test_product_image_model import make_image

Status = CatalogProduct.Status
VIEW = "products.product.view"
UPDATE = "products.product.update"
IMAGE_KEYS = {"id", "variant_id", "image", "is_main", "sort_order"}


def create_url(store, product):
    return reverse(
        "store-catalog-product-image-create", args=[store.pk, product.pk]
    )


def detail_url(store, image):
    return reverse("store-catalog-image-detail", args=[store.pk, image.pk])


def main_url(store, image):
    return reverse("store-catalog-image-main", args=[store.pk, image.pk])


def foreign_product(**kwargs):
    other_owner, other_store = make_store()
    return make_product(store=other_store, created_by=other_owner, **kwargs)


class SellerImageBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.member, _ = add_member(self.store, [UPDATE])
        self.api = client_for(self.member)
        self.product = make_product(store=self.store, status=Status.DRAFT)

    def post_image(self, product=None, **data):
        payload = {"image": upload()}
        payload.update(data)
        return self.api.post(
            create_url(self.store, product or self.product),
            payload,
            format="multipart",
        )

    def row_of(self, response):
        return ProductImage.objects.get(pk=response.data["id"])

    def count(self):
        return ProductImage.objects.count()


class AddSellerImageTests(SellerImageBase):
    def test_create_returns_201_and_fields(self):
        response = self.post_image()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), IMAGE_KEYS)
        row = ProductImage.objects.get()
        self.assertEqual(response.data["id"], row.pk)
        self.assertEqual(row.product_id, self.product.pk)
        self.assertTrue(response.data["is_main"])
        self.assertTrue(response.data["image"].startswith("/media/products/images/"))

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

    def test_variant_of_other_product_400(self):
        other = make_product(store=self.store, status=Status.DRAFT)
        variant = make_variant(other)
        response = self.post_image(variant_id=variant.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_missing_file_400(self):
        url = create_url(self.store, self.product)
        response = self.api.post(url, {}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_unknown_field_400(self):
        response = self.post_image(color="red")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_rejected_product_allowed(self):
        product = make_product(store=self.store, status=Status.REJECTED)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 201)

    def test_pending_product_403(self):
        product = make_product(store=self.store, status=Status.PENDING)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_approved_own_product_403(self):
        product = make_product(store=self.store, status=Status.APPROVED)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_foreign_approved_product_403(self):
        product = make_product(status=Status.APPROVED)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_foreign_draft_product_404(self):
        product = foreign_product(status=Status.DRAFT)
        response = self.post_image(product=product)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.count(), 0)

    def test_eleventh_image_400(self):
        for index in range(10):
            make_image(self.product, is_main=(index == 0))
        response = self.post_image()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count(), 10)


class DeleteSellerImageTests(SellerImageBase):
    def test_delete_returns_204_and_removes_row(self):
        image = self.row_of(self.post_image())
        response = self.api.delete(detail_url(self.store, image))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.count(), 0)

    def test_delete_removes_file(self):
        image = self.row_of(self.post_image())
        path = Path(self.media_root, image.image.name)
        self.assertTrue(path.exists())
        with self.captureOnCommitCallbacks(execute=True):
            response = self.api.delete(detail_url(self.store, image))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(path.exists())

    def test_delete_main_promotes_other(self):
        first = self.row_of(self.post_image())
        second = self.row_of(self.post_image())
        self.api.delete(detail_url(self.store, first))
        second.refresh_from_db()
        self.assertTrue(second.is_main)

    def test_approved_own_product_403(self):
        product = make_product(store=self.store, status=Status.APPROVED)
        image = make_image(product, is_main=True)
        response = self.api.delete(detail_url(self.store, image))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 1)

    def test_foreign_approved_product_403(self):
        product = make_product(status=Status.APPROVED)
        image = make_image(product, is_main=True)
        response = self.api.delete(detail_url(self.store, image))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 1)

    def test_foreign_draft_product_404(self):
        product = foreign_product(status=Status.DRAFT)
        image = make_image(product, is_main=True)
        response = self.api.delete(detail_url(self.store, image))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.count(), 1)

    def test_unknown_image_404(self):
        url = reverse("store-catalog-image-detail", args=[self.store.pk, 999999])
        self.assertEqual(self.api.delete(url).status_code, 404)


class SetMainSellerImageTests(SellerImageBase):
    def test_set_main_returns_200_and_unsets_previous(self):
        first = self.row_of(self.post_image())
        second = self.row_of(self.post_image())
        response = self.api.post(main_url(self.store, second))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), IMAGE_KEYS)
        self.assertTrue(response.data["is_main"])
        first.refresh_from_db()
        self.assertFalse(first.is_main)
        mains = ProductImage.objects.filter(product=self.product, is_main=True)
        self.assertEqual(mains.count(), 1)

    def test_approved_own_product_403(self):
        product = make_product(store=self.store, status=Status.APPROVED)
        main = make_image(product, is_main=True)
        other = make_image(product)
        response = self.api.post(main_url(self.store, other))
        self.assertEqual(response.status_code, 403)
        main.refresh_from_db()
        self.assertTrue(main.is_main)

    def test_foreign_draft_product_404(self):
        product = foreign_product(status=Status.DRAFT)
        image = make_image(product, is_main=True)
        response = self.api.post(main_url(self.store, image))
        self.assertEqual(response.status_code, 404)

    def test_unknown_image_404(self):
        url = reverse("store-catalog-image-main", args=[self.store.pk, 999999])
        self.assertEqual(self.api.post(url).status_code, 404)


class SellerImagePermissionTests(SellerImageBase):
    def setUp(self):
        super().setUp()
        self.image = make_image(self.product, is_main=True)

    def check_denied(self, api, expected):
        responses = [
            api.post(
                create_url(self.store, self.product),
                {"image": upload()},
                format="multipart",
            ),
            api.delete(detail_url(self.store, self.image)),
            api.post(main_url(self.store, self.image)),
        ]
        for response in responses:
            self.assertEqual(response.status_code, expected)
        self.assertEqual(self.count(), 1)

    def test_anonymous_gets_401(self):
        self.check_denied(APIClient(), 401)

    def test_view_only_member_gets_403(self):
        viewer, _ = add_member(self.store, [VIEW])
        self.check_denied(client_for(viewer), 403)

    def test_non_member_gets_404(self):
        self.check_denied(client_for(make_user()), 404)


class SellerDetailImagesTests(SellerImageBase):
    def setUp(self):
        super().setUp()
        viewer, _ = add_member(self.store, [VIEW])
        self.reader = client_for(viewer)

    def detail(self, product):
        url = reverse(
            "store-catalog-product-detail", args=[self.store.pk, product.pk]
        )
        return self.reader.get(url)

    def test_detail_has_empty_images_list(self):
        response = self.detail(self.product)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["images"], [])

    def test_detail_images_in_upload_order(self):
        ids = [self.post_image().data["id"] for _ in range(3)]
        images = self.detail(self.product).data["images"]
        self.assertEqual([item["id"] for item in images], ids)
        self.assertEqual([item["is_main"] for item in images], [True, False, False])
        self.assertEqual(set(images[0]), IMAGE_KEYS)

    def test_detail_of_visible_foreign_product_shows_images(self):
        product = make_product(status=Status.APPROVED)
        image = make_image(product, is_main=True)
        images = self.detail(product).data["images"]
        self.assertEqual([item["id"] for item in images], [image.pk])