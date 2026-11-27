from pathlib import Path

from apps.access.factories import make_store, make_user
from apps.catalog.common.images import PRODUCT_IMAGE_MAX_BYTES
from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
    ProductNotEditableError,
)
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, ProductImage
from apps.catalog.products import image_services
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_request_logo_services import SVG, upload
from apps.core.models import AuditLog

Status = CatalogProduct.Status


class ImageTestBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.actor = make_user()
        self.owner, self.store = make_store()
        self.product = make_product(store=self.store, status=Status.DRAFT)

    def add(self, product=None, store=None, image=None, **kwargs):
        if image is None:
            image = upload()
        return image_services.add_image(
            actor=self.actor,
            store=store,
            product=product or self.product,
            image=image,
            **kwargs,
        )

    def delete(self, image, store=None):
        image_services.delete_image(actor=self.actor, store=store, image=image)

    def set_main(self, image, store=None):
        return image_services.set_main_image(
            actor=self.actor, store=store, image=image
        )

    def set_status(self, status):
        CatalogProduct.objects.filter(pk=self.product.pk).update(status=status)

    def products_folder_exists(self):
        return Path(self.media_root, "products").exists()

    def audit_count(self, action):
        return AuditLog.objects.filter(action=action).count()

    def mains(self):
        return list(ProductImage.objects.filter(product=self.product, is_main=True))


class AddImageTests(ImageTestBase):
    def test_first_image_becomes_main(self):
        image = self.add()
        image.refresh_from_db()
        self.assertIs(image.is_main, True)

    def test_second_image_is_not_main(self):
        first = self.add()
        second = self.add()
        second.refresh_from_db()
        self.assertIs(second.is_main, False)
        self.assertEqual(self.mains(), [first])

    def test_sort_order_grows_with_each_upload(self):
        images = [self.add() for _ in range(3)]
        self.assertEqual([image.sort_order for image in images], [0, 1, 2])

    def test_file_is_saved_under_products_folder_with_random_name(self):
        image = self.add()
        image.refresh_from_db()
        self.assertTrue(image.image.name.startswith("products/images/"))
        self.assertTrue(self.stored_path(image.image).is_file())
        self.assertEqual(len(Path(image.image.name).stem), 32)

    def test_image_can_be_linked_to_variant_of_same_product(self):
        variant = make_variant(self.product, name="Red")
        image = self.add(variant=variant)
        image.refresh_from_db()
        self.assertEqual(image.variant_id, variant.pk)

    def test_variant_of_other_product_is_rejected(self):
        other = make_product(store=self.store)
        foreign = make_variant(other, name="Blue")
        with self.assertRaises(CatalogValidationError):
            self.add(variant=foreign)
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_eleventh_image_is_rejected(self):
        for _ in range(ProductImage.MAX_PER_PRODUCT):
            self.add()
        with self.assertRaises(CatalogValidationError):
            self.add()
        self.assertEqual(
            ProductImage.objects.filter(product=self.product).count(),
            ProductImage.MAX_PER_PRODUCT,
        )

    def test_svg_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.add(image=upload("a.svg", SVG, "image/svg+xml"))
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_fake_image_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.add(image=upload("a.png", b"not an image"))
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_oversized_image_is_rejected_and_nothing_is_saved(self):
        big = upload("a.png", b"x" * (PRODUCT_IMAGE_MAX_BYTES + 1))
        with self.assertRaises(CatalogValidationError):
            self.add(image=big)
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_add_writes_audit_log(self):
        self.add()
        self.assertEqual(self.audit_count("catalog.product_image_added"), 1)


class AddPermissionTests(ImageTestBase):
    def test_store_can_add_to_own_draft(self):
        self.add(store=self.store)
        self.assertEqual(ProductImage.objects.count(), 1)

    def test_store_can_add_to_own_rejected_product(self):
        self.set_status(Status.REJECTED)
        self.add(store=self.store)
        self.assertEqual(ProductImage.objects.count(), 1)

    def test_store_cannot_add_to_approved_product(self):
        self.set_status(Status.APPROVED)
        with self.assertRaises(ProductNotEditableError):
            self.add(store=self.store)
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_store_cannot_add_to_pending_product(self):
        self.set_status(Status.PENDING)
        with self.assertRaises(ProductNotEditableError):
            self.add(store=self.store)
        self.assertEqual(ProductImage.objects.count(), 0)

    def test_store_cannot_add_to_product_of_other_store(self):
        _owner, other_store = make_store()
        with self.assertRaises(ProductNotEditableError):
            self.add(store=other_store)
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertFalse(self.products_folder_exists())

    def test_admin_can_add_to_approved_product(self):
        self.set_status(Status.APPROVED)
        self.add(store=None)
        self.assertEqual(ProductImage.objects.count(), 1)


class DeleteImageTests(ImageTestBase):
    def test_delete_removes_the_row(self):
        image = self.add()
        self.delete(image)
        self.assertEqual(ProductImage.objects.count(), 0)

    def test_file_is_deleted_after_commit(self):
        image = self.add()
        path = self.stored_path(image.image)
        with self.captureOnCommitCallbacks(execute=True):
            self.delete(image)
        self.assertFalse(path.exists())

    def test_file_is_kept_until_commit(self):
        image = self.add()
        path = self.stored_path(image.image)
        self.delete(image)
        self.assertTrue(path.is_file())

    def test_deleting_main_promotes_oldest_remaining(self):
        first = self.add()
        second = self.add()
        third = self.add()
        self.delete(first)
        second.refresh_from_db()
        third.refresh_from_db()
        self.assertIs(second.is_main, True)
        self.assertIs(third.is_main, False)

    def test_deleting_non_main_keeps_main(self):
        first = self.add()
        second = self.add()
        self.delete(second)
        self.assertEqual(self.mains(), [first])

    def test_deleting_last_image_leaves_none(self):
        image = self.add()
        self.delete(image)
        self.assertEqual(self.mains(), [])
        self.assertEqual(ProductImage.objects.count(), 0)

    def test_store_cannot_delete_image_of_approved_product(self):
        image = self.add()
        self.set_status(Status.APPROVED)
        with self.assertRaises(ProductNotEditableError):
            self.delete(image, store=self.store)
        self.assertEqual(ProductImage.objects.count(), 1)

    def test_store_cannot_delete_image_of_other_store_product(self):
        image = self.add()
        _owner, other_store = make_store()
        with self.assertRaises(ProductNotEditableError):
            self.delete(image, store=other_store)
        self.assertEqual(ProductImage.objects.count(), 1)

    def test_delete_writes_audit_log(self):
        image = self.add()
        self.delete(image)
        self.assertEqual(self.audit_count("catalog.product_image_deleted"), 1)

    def test_deleting_missing_image_raises_not_found(self):
        image = self.add()
        self.delete(image)
        with self.assertRaises(CatalogItemNotFoundError):
            self.delete(image)


class SetMainImageTests(ImageTestBase):
    def test_set_main_moves_the_flag(self):
        first = self.add()
        second = self.add()
        self.set_main(second)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertIs(first.is_main, False)
        self.assertIs(second.is_main, True)

    def test_already_main_changes_nothing_and_writes_no_log(self):
        first = self.add()
        self.set_main(first)
        self.assertEqual(self.mains(), [first])
        self.assertEqual(self.audit_count("catalog.product_image_main_changed"), 0)

    def test_set_main_writes_audit_log(self):
        self.add()
        second = self.add()
        self.set_main(second)
        self.assertEqual(self.audit_count("catalog.product_image_main_changed"), 1)

    def test_only_one_main_remains_after_several_changes(self):
        first = self.add()
        second = self.add()
        third = self.add()
        self.set_main(third)
        self.set_main(second)
        self.set_main(first)
        self.assertEqual(self.mains(), [first])

    def test_main_of_other_product_is_not_affected(self):
        other = make_product(store=self.store)
        other_main = self.add(product=other)
        self.add()
        second = self.add()
        self.set_main(second)
        other_main.refresh_from_db()
        self.assertIs(other_main.is_main, True)

    def test_store_can_change_main_on_draft(self):
        self.add()
        second = self.add()
        self.set_main(second, store=self.store)
        self.assertEqual(self.mains(), [second])

    def test_store_cannot_change_main_on_approved_product(self):
        first = self.add()
        second = self.add()
        self.set_status(Status.APPROVED)
        with self.assertRaises(ProductNotEditableError):
            self.set_main(second, store=self.store)
        self.assertEqual(self.mains(), [first])

    def test_store_cannot_change_main_of_other_store_product(self):
        first = self.add()
        second = self.add()
        _owner, other_store = make_store()
        with self.assertRaises(ProductNotEditableError):
            self.set_main(second, store=other_store)
        self.assertEqual(self.mains(), [first])