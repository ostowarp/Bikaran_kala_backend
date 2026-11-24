from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.exceptions import (
    CatalogValidationError,
    ImmutableFieldError,
    ProductNotEditableError,
)
from apps.catalog.factories import (
    make_attribute,
    make_brand,
    make_category,
    make_option,
    make_product,
    make_unit,
)
from apps.catalog.models import (
    CatalogProduct,
    CategoryAttribute,
    ProductSpecValue,
)
from apps.catalog.products.services import create_product, update_product
from apps.core.models import AuditLog

DRAFT = CatalogProduct.Status.DRAFT
PENDING = CatalogProduct.Status.PENDING
APPROVED = CatalogProduct.Status.APPROVED
REJECTED = CatalogProduct.Status.REJECTED


class ProductServiceTestCase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        _other_owner, self.other_store = make_store()
        self.admin = make_user()


class CreateProductTests(ProductServiceTestCase):
    def test_store_product_is_draft_with_creator(self):
        product = create_product(actor=self.owner, store=self.store, name="شیر")
        self.assertEqual(product.status, DRAFT)
        self.assertEqual(product.created_by_id, self.owner.pk)
        self.assertEqual(product.created_by_store_id, self.store.pk)

    def test_admin_product_has_no_store(self):
        product = create_product(actor=self.admin, store=None, name="شیر")
        self.assertIsNone(product.created_by_store_id)

    def test_default_variant_is_created(self):
        product = create_product(actor=self.owner, store=self.store, name="شیر")
        self.assertEqual(product.variants.count(), 1)
        self.assertTrue(product.variants.first().is_default)

    def test_name_is_normalized(self):
        product = create_product(
            actor=self.owner,
            store=self.store,
            name="  \u0643\u062a\u0627\u0628   \u0646\u0648 ",
        )
        self.assertEqual(product.name, "\u06a9\u062a\u0627\u0628 \u0646\u0648")

    def test_blank_name_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            create_product(actor=self.owner, store=self.store, name="   ")

    def test_unit_comes_from_category_default(self):
        unit = make_unit()
        category = make_category(default_unit=unit)
        product = create_product(
            actor=self.owner, store=self.store, name="شیر", category=category
        )
        self.assertEqual(product.unit_id, unit.pk)
        plain = create_product(
            actor=self.owner, store=self.store, name="ماست", category=make_category()
        )
        self.assertIsNone(plain.unit_id)

    def test_inactive_relations_are_rejected(self):
        with self.assertRaises(CatalogValidationError):
            create_product(
                actor=self.owner,
                store=self.store,
                name="شیر",
                brand=make_brand(is_active=False),
            )
        with self.assertRaises(CatalogValidationError):
            create_product(
                actor=self.owner,
                store=self.store,
                name="شیر",
                category=make_category(is_active=False),
            )
        with self.assertRaises(CatalogValidationError):
            create_product(
                actor=self.owner,
                store=self.store,
                name="شیر",
                unit=make_unit(is_active=False),
            )

    def test_category_with_children_is_rejected(self):
        parent = make_category()
        make_category(parent=parent)
        with self.assertRaises(CatalogValidationError):
            create_product(
                actor=self.owner, store=self.store, name="شیر", category=parent
            )


class StoreUpdateTests(ProductServiceTestCase):
    def test_store_updates_own_draft(self):
        product = make_product(store=self.store, created_by=self.owner, status=DRAFT)
        update_product(
            actor=self.owner, store=self.store, product=product, name="نام تازه"
        )
        product.refresh_from_db()
        self.assertEqual(product.name, "نام تازه")

    def test_rejected_product_stays_rejected_after_edit(self):
        product = make_product(store=self.store, created_by=self.owner, status=REJECTED)
        update_product(
            actor=self.owner, store=self.store, product=product, name="نام تازه"
        )
        product.refresh_from_db()
        self.assertEqual(product.status, REJECTED)
        self.assertEqual(product.name, "نام تازه")

    def test_pending_product_is_locked(self):
        product = make_product(store=self.store, created_by=self.owner, status=PENDING)
        with self.assertRaises(ProductNotEditableError):
            update_product(
                actor=self.owner, store=self.store, product=product, name="نام تازه"
            )

    def test_approved_product_is_locked_for_store(self):
        product = make_product(store=self.store, created_by=self.owner, status=APPROVED)
        with self.assertRaises(ProductNotEditableError):
            update_product(
                actor=self.owner, store=self.store, product=product, name="نام تازه"
            )

    def test_other_store_product_is_rejected(self):
        product = make_product(store=self.other_store, status=DRAFT)
        with self.assertRaises(ProductNotEditableError):
            update_product(
                actor=self.owner, store=self.store, product=product, name="نام تازه"
            )

    def test_store_cannot_change_is_active(self):
        product = make_product(store=self.store, created_by=self.owner, status=DRAFT)
        with self.assertRaises(CatalogValidationError):
            update_product(
                actor=self.owner, store=self.store, product=product, is_active=False
            )


class AdminUpdateTests(ProductServiceTestCase):
    def test_admin_updates_approved_product_of_any_store(self):
        product = make_product(store=self.other_store, status=APPROVED)
        update_product(
            actor=self.admin, store=None, product=product, name="نام ویرایش‌شده"
        )
        product.refresh_from_db()
        self.assertEqual(product.name, "نام ویرایش‌شده")

    def test_admin_can_change_is_active(self):
        product = make_product(store=self.store, status=APPROVED)
        update_product(actor=self.admin, store=None, product=product, is_active=False)
        product.refresh_from_db()
        self.assertFalse(product.is_active)

    def test_status_is_immutable(self):
        product = make_product(store=self.store, status=DRAFT)
        with self.assertRaises(ImmutableFieldError):
            update_product(
                actor=self.admin, store=None, product=product, status=APPROVED
            )

    def test_unknown_field_is_rejected(self):
        product = make_product(store=self.store, status=DRAFT)
        with self.assertRaises(CatalogValidationError):
            update_product(actor=self.admin, store=None, product=product, price=100)


class CategoryChangeTests(ProductServiceTestCase):
    def setUp(self):
        super().setUp()
        self.attribute = make_attribute()
        self.option = make_option(self.attribute)
        self.old_category = make_category()
        CategoryAttribute.objects.create(
            category=self.old_category,
            attribute=self.attribute,
            role=CategoryAttribute.Role.SPEC,
        )

    def test_category_change_without_values_is_allowed(self):
        unit = make_unit()
        new_category = make_category(default_unit=unit)
        product = make_product(store=self.store, category=self.old_category)
        update_product(
            actor=self.admin, store=None, product=product, category=new_category
        )
        product.refresh_from_db()
        self.assertEqual(product.category_id, new_category.pk)
        self.assertEqual(product.unit_id, unit.pk)

    def test_incompatible_category_change_is_rejected(self):
        product = make_product(store=self.store, category=self.old_category)
        ProductSpecValue.objects.create(
            product=product, attribute=self.attribute, option=self.option
        )
        with self.assertRaises(CatalogValidationError):
            update_product(
                actor=self.admin,
                store=None,
                product=product,
                category=make_category(),
            )

    def test_compatible_category_change_is_allowed(self):
        product = make_product(store=self.store, category=self.old_category)
        ProductSpecValue.objects.create(
            product=product, attribute=self.attribute, option=self.option
        )
        new_category = make_category()
        CategoryAttribute.objects.create(
            category=new_category,
            attribute=self.attribute,
            role=CategoryAttribute.Role.SPEC,
        )
        update_product(
            actor=self.admin, store=None, product=product, category=new_category
        )
        product.refresh_from_db()
        self.assertEqual(product.category_id, new_category.pk)


class AuditLogTests(ProductServiceTestCase):
    def test_create_is_logged(self):
        create_product(actor=self.owner, store=self.store, name="شیر")
        log = AuditLog.objects.get(action="catalog.product_created")
        self.assertEqual(log.metadata["name"], "شیر")

    def test_update_is_logged_with_changed_fields(self):
        product = make_product(store=self.store, created_by=self.owner, status=DRAFT)
        update_product(
            actor=self.owner, store=self.store, product=product, name="نام تازه"
        )
        log = AuditLog.objects.get(action="catalog.product_updated")
        self.assertIn("name", log.metadata["changed"])

    def test_update_without_real_change_is_not_logged(self):
        product = make_product(store=self.store, created_by=self.owner, status=DRAFT)
        update_product(
            actor=self.owner, store=self.store, product=product, name=product.name
        )
        self.assertFalse(
            AuditLog.objects.filter(action="catalog.product_updated").exists()
        )