from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.exceptions import (
    CatalogValidationError,
    ImmutableFieldError,
    ProductNotEditableError,
)
from apps.catalog.factories import make_attribute, make_category, make_option
from apps.catalog.models import CatalogProduct, CategoryAttribute, ProductVariant
from apps.catalog.products.services import create_product
from apps.catalog.products.variant_services import (
    create_variant,
    set_default_variant,
    set_variant_options,
    update_variant,
    variant_problems,
)
from apps.core.models import AuditLog

VARIANT_ROLE = CategoryAttribute.Role.VARIANT
SPEC_ROLE = CategoryAttribute.Role.SPEC


def link_attribute(category, attribute, role):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, role=role
    )


class VariantTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.admin = make_user()
        self.category = make_category()
        self.color = make_attribute()
        self.size = make_attribute()
        self.red = make_option(self.color)
        self.blue = make_option(self.color)
        self.s1 = make_option(self.size)
        link_attribute(self.category, self.color, VARIANT_ROLE)
        link_attribute(self.category, self.size, VARIANT_ROLE)
        self.product = create_product(
            actor=self.owner,
            store=self.store,
            name="گوشی",
            category=self.category,
        )
        self.default = self.product.variants.get(is_default=True)

    def add(self, **kwargs):
        return create_variant(
            actor=self.owner, store=self.store, product=self.product, **kwargs
        )

    def approve(self):
        CatalogProduct.objects.filter(pk=self.product.pk).update(
            status=CatalogProduct.Status.APPROVED
        )


class CreateVariantTests(VariantTestBase):
    def test_create_simple_variant(self):
        variant = self.add(name="  آبی  ")
        self.assertEqual(variant.name, "آبی")
        self.assertFalse(variant.is_default)
        self.assertTrue(variant.is_active)
        self.assertEqual(self.product.variants.count(), 2)

    def test_create_with_options(self):
        variant = self.add(option_values={self.color: self.red, self.size: self.s1})
        self.assertEqual(variant.option_values.count(), 2)

    def test_create_over_limit(self):
        ProductVariant.objects.bulk_create(
            [
                ProductVariant(product=self.product)
                for _ in range(CatalogProduct.MAX_VARIANTS - 1)
            ]
        )
        self.assertEqual(self.product.variants.count(), CatalogProduct.MAX_VARIANTS)
        with self.assertRaises(CatalogValidationError):
            self.add()
        self.assertEqual(self.product.variants.count(), CatalogProduct.MAX_VARIANTS)

    def test_admin_can_add_to_approved_product(self):
        self.approve()
        variant = create_variant(
            actor=self.admin, store=None, product=self.product, name="ادمین"
        )
        self.assertEqual(variant.product_id, self.product.pk)

    def test_seller_cannot_add_to_approved_product(self):
        self.approve()
        with self.assertRaises(ProductNotEditableError):
            self.add()

    def test_other_store_rejected(self):
        _, other_store = make_store()
        with self.assertRaises(ProductNotEditableError):
            create_variant(
                actor=self.owner, store=other_store, product=self.product
            )

    def test_duplicate_combination_rejected(self):
        self.add(option_values={self.color: self.red})
        with self.assertRaises(CatalogValidationError):
            self.add(option_values={self.color: self.red})


class OptionValueTests(VariantTestBase):
    def test_options_need_category(self):
        product = create_product(
            actor=self.owner, store=self.store, name="بدون دسته"
        )
        with self.assertRaises(CatalogValidationError):
            create_variant(
                actor=self.owner,
                store=self.store,
                product=product,
                option_values={self.color: self.red},
            )

    def test_spec_role_attribute_rejected(self):
        spec = make_attribute()
        link_attribute(self.category, spec, SPEC_ROLE)
        option = make_option(spec)
        with self.assertRaises(CatalogValidationError):
            self.add(option_values={spec: option})

    def test_attribute_outside_category_rejected(self):
        other = make_attribute()
        option = make_option(other)
        with self.assertRaises(CatalogValidationError):
            self.add(option_values={other: option})

    def test_inactive_option_rejected(self):
        inactive = make_option(self.color, is_active=False)
        with self.assertRaises(CatalogValidationError):
            self.add(option_values={self.color: inactive})

    def test_option_of_other_attribute_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.add(option_values={self.color: self.s1})

    def test_set_options_replaces_all(self):
        variant = self.add(option_values={self.color: self.red, self.size: self.s1})
        set_variant_options(
            actor=self.owner,
            store=self.store,
            variant=variant,
            option_values={self.color: self.blue},
        )
        values = list(variant.option_values.all())
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0].option_id, self.blue.pk)

    def test_set_options_empty_clears(self):
        variant = self.add(option_values={self.color: self.red})
        set_variant_options(
            actor=self.owner, store=self.store, variant=variant, option_values={}
        )
        self.assertEqual(variant.option_values.count(), 0)


class UpdateVariantTests(VariantTestBase):
    def test_update_name(self):
        variant = self.add(name="قرمز")
        variant = update_variant(
            actor=self.owner, store=self.store, variant=variant, name="  آبی "
        )
        self.assertEqual(variant.name, "آبی")

    def test_deactivate_normal_variant(self):
        variant = self.add()
        variant = update_variant(
            actor=self.owner, store=self.store, variant=variant, is_active=False
        )
        self.assertFalse(variant.is_active)

    def test_cannot_deactivate_default_variant(self):
        with self.assertRaises(CatalogValidationError):
            update_variant(
                actor=self.owner,
                store=self.store,
                variant=self.default,
                is_active=False,
            )

    def test_unknown_field_rejected(self):
        with self.assertRaises(CatalogValidationError):
            update_variant(
                actor=self.owner, store=self.store, variant=self.default, color="x"
            )

    def test_is_default_is_immutable(self):
        variant = self.add()
        with self.assertRaises(ImmutableFieldError):
            update_variant(
                actor=self.owner, store=self.store, variant=variant, is_default=True
            )


class DefaultVariantTests(VariantTestBase):
    def test_set_default_switches(self):
        variant = self.add()
        set_default_variant(actor=self.owner, store=self.store, variant=variant)
        variant.refresh_from_db()
        self.default.refresh_from_db()
        self.assertTrue(variant.is_default)
        self.assertFalse(self.default.is_default)
        self.assertEqual(self.product.variants.filter(is_default=True).count(), 1)

    def test_set_default_on_inactive_rejected(self):
        variant = self.add()
        update_variant(
            actor=self.owner, store=self.store, variant=variant, is_active=False
        )
        with self.assertRaises(CatalogValidationError):
            set_default_variant(actor=self.owner, store=self.store, variant=variant)


class VariantProblemsTests(VariantTestBase):
    def test_single_variant_without_options_is_fine(self):
        self.assertEqual(variant_problems(self.product), [])

    def test_multiple_variants_missing_options(self):
        self.add(name="دوم")
        self.assertEqual(len(variant_problems(self.product)), 2)

    def test_multiple_variants_complete(self):
        set_variant_options(
            actor=self.owner,
            store=self.store,
            variant=self.default,
            option_values={self.color: self.red},
        )
        self.add(option_values={self.color: self.blue})
        self.assertEqual(variant_problems(self.product), [])

    def test_no_active_variant(self):
        ProductVariant.objects.filter(product=self.product).update(is_active=False)
        self.assertEqual(len(variant_problems(self.product)), 1)


class VariantAuditTests(VariantTestBase):
    def test_create_is_logged(self):
        self.add(name="x")
        log = AuditLog.objects.get(action="catalog.variant_created")
        self.assertEqual(log.metadata["product_id"], self.product.pk)

    def test_no_change_is_not_logged(self):
        update_variant(
            actor=self.owner, store=self.store, variant=self.default, name=""
        )
        self.assertFalse(
            AuditLog.objects.filter(action="catalog.variant_updated").exists()
        )

    def test_default_change_is_logged(self):
        variant = self.add()
        set_default_variant(actor=self.owner, store=self.store, variant=variant)
        log = AuditLog.objects.get(action="catalog.variant_default_changed")
        self.assertEqual(log.metadata["previous_variant_id"], self.default.pk)