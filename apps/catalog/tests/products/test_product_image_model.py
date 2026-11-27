from django.db import IntegrityError, transaction

from apps.access.factories import make_user
from apps.catalog.factories import make_variant
from apps.catalog.models import ProductImage
from apps.catalog.products import services as product_services
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_request_logo_services import upload


def make_draft(name="Alpha"):
    return product_services.create_product(
        actor=make_user(), store=None, name=name
    )


def make_image(product, **kwargs):
    return ProductImage.objects.create(product=product, image=upload(), **kwargs)


class ProductImageModelTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.product = make_draft()

    def test_defaults(self):
        image = make_image(self.product)
        image.refresh_from_db()
        self.assertIs(image.is_main, False)
        self.assertEqual(image.sort_order, 0)
        self.assertIsNone(image.variant)
        self.assertIsNotNone(image.created_at)

    def test_image_is_saved_under_products_folder(self):
        image = make_image(self.product)
        image.refresh_from_db()
        self.assertTrue(image.image.name.startswith("products/images/"))
        self.assertTrue(self.stored_path(image.image).is_file())

    def test_product_images_are_ordered_by_sort_order_then_id(self):
        first = make_image(self.product, sort_order=2)
        second = make_image(self.product, sort_order=0)
        third = make_image(self.product, sort_order=1)
        ids = list(self.product.images.values_list("pk", flat=True))
        self.assertEqual(ids, [second.pk, third.pk, first.pk])

    def test_second_main_image_for_same_product_is_rejected(self):
        make_image(self.product, is_main=True)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_image(self.product, is_main=True)

    def test_main_images_of_different_products_are_allowed(self):
        other = make_draft("Beta")
        make_image(self.product, is_main=True)
        make_image(other, is_main=True)
        self.assertEqual(ProductImage.objects.filter(is_main=True).count(), 2)

    def test_many_non_main_images_are_allowed(self):
        for _ in range(3):
            make_image(self.product)
        self.assertEqual(self.product.images.filter(is_main=False).count(), 3)

    def test_main_can_move_to_another_image(self):
        first = make_image(self.product, is_main=True)
        second = make_image(self.product)
        first.is_main = False
        first.save()
        second.is_main = True
        second.save()
        mains = list(self.product.images.filter(is_main=True))
        self.assertEqual(mains, [second])

    def test_variant_is_optional(self):
        image = make_image(self.product)
        self.assertIsNone(image.variant_id)

    def test_image_can_be_linked_to_a_variant(self):
        variant = make_variant(self.product, name="Red")
        image = make_image(self.product, variant=variant)
        self.assertEqual(list(variant.images.all()), [image])

    def test_deleting_variant_deletes_its_images(self):
        variant = make_variant(self.product, name="Red")
        make_image(self.product, variant=variant)
        keep = make_image(self.product)
        variant.delete()
        self.assertEqual(list(self.product.images.all()), [keep])