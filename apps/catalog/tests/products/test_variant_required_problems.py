from django.test import TestCase

from apps.access.factories import make_user
from apps.catalog.factories import make_attribute, make_category, make_option
from apps.catalog.models import CategoryAttribute
from apps.catalog.products.services import create_product
from apps.catalog.products.variant_services import (
    create_variant,
    set_variant_options,
    update_variant,
    variant_problems,
)

VARIANT = CategoryAttribute.Role.VARIANT
SPEC = CategoryAttribute.Role.SPEC


class RequiredVariantProblemsTests(TestCase):
    def setUp(self):
        self.admin = make_user()
        self.color = make_attribute(value_type="color")
        self.storage = make_attribute()
        self.red = make_option(self.color)
        self.blue = make_option(self.color)
        self.gb128 = make_option(self.storage)
        self.category = make_category()
        self.product = create_product(
            actor=self.admin, store=None, name="Alpha", category=self.category
        )
        self.default = self.product.variants.get(is_default=True)

    def link(self, attribute, *, required, role=VARIANT, active=True):
        return CategoryAttribute.objects.create(
            category=self.category,
            attribute=attribute,
            role=role,
            is_required=required,
            is_active=active,
        )

    def set_options(self, variant, values):
        set_variant_options(
            actor=self.admin, store=None, variant=variant, option_values=values
        )

    def add(self, values=None, name=""):
        return create_variant(
            actor=self.admin,
            store=None,
            product=self.product,
            name=name,
            option_values=values,
        )

    def test_missing_required_attribute_is_reported(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True)
        self.set_options(self.default, {self.color: self.red})
        self.add({self.color: self.blue, self.storage: self.gb128})
        problems = variant_problems(self.product)
        self.assertEqual(len(problems), 1)
        self.assertIn(self.storage.name, problems[0])

    def test_optional_attribute_may_be_missing(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=False)
        self.set_options(self.default, {self.color: self.red})
        self.add({self.color: self.blue})
        self.assertEqual(variant_problems(self.product), [])

    def test_partial_combinations_are_fine_when_required_present(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True)
        self.set_options(
            self.default, {self.color: self.red, self.storage: self.gb128}
        )
        self.add({self.color: self.blue, self.storage: self.gb128})
        self.assertEqual(variant_problems(self.product), [])

    def test_single_variant_ignores_required_attributes(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True)
        self.assertEqual(variant_problems(self.product), [])

    def test_variant_without_any_option_gets_only_one_problem(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True)
        self.add({self.color: self.red, self.storage: self.gb128})
        self.assertEqual(len(variant_problems(self.product)), 1)

    def test_inactive_required_link_is_ignored(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True, active=False)
        self.set_options(self.default, {self.color: self.red})
        self.add({self.color: self.blue})
        self.assertEqual(variant_problems(self.product), [])

    def test_required_spec_role_is_not_counted(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True, role=SPEC)
        self.set_options(self.default, {self.color: self.red})
        self.add({self.color: self.blue})
        self.assertEqual(variant_problems(self.product), [])

    def test_inactive_variant_is_not_checked(self):
        self.link(self.color, required=True)
        self.link(self.storage, required=True)
        self.set_options(
            self.default, {self.color: self.red, self.storage: self.gb128}
        )
        extra = self.add({self.color: self.blue})
        update_variant(
            actor=self.admin, store=None, variant=extra, is_active=False
        )
        self.assertEqual(variant_problems(self.product), [])

    def test_product_without_category_does_not_crash(self):
        product = create_product(actor=self.admin, store=None, name="Beta")
        create_variant(
            actor=self.admin, store=None, product=product, name="Second"
        )
        self.assertEqual(len(variant_problems(product)), 2)