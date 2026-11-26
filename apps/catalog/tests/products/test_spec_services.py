from decimal import Decimal

from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.exceptions import CatalogValidationError, ProductNotEditableError
from apps.catalog.factories import (
    make_attribute,
    make_category,
    make_option,
    make_unit,
)
from apps.catalog.models import (
    Attribute,
    CatalogProduct,
    CategoryAttribute,
    ProductSpecValue,
)
from apps.catalog.products.services import create_product
from apps.catalog.products.spec_services import (
    approve_product,
    missing_required_specs,
    set_product_specs,
)
from apps.catalog.products.variant_services import create_variant
from apps.core.models import AuditLog

TYPES = Attribute.ValueType
SPEC = CategoryAttribute.Role.SPEC
VARIANT = CategoryAttribute.Role.VARIANT


def link(category, attribute, role=SPEC, **kwargs):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, role=role, **kwargs
    )


class SpecTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.admin = make_user()
        self.category = make_category()
        self.screen = make_attribute(value_type=TYPES.NUMBER)
        self.five_g = make_attribute(value_type=TYPES.BOOLEAN)
        self.note = make_attribute(value_type=TYPES.TEXT)
        self.os = make_attribute(value_type=TYPES.SELECT)
        self.features = make_attribute(value_type=TYPES.MULTI_SELECT)
        for attribute in (self.screen, self.five_g, self.note, self.os, self.features):
            link(self.category, attribute)
        self.android = make_option(self.os)
        self.ios = make_option(self.os)
        self.nfc = make_option(self.features)
        self.wifi = make_option(self.features)
        self.product = create_product(
            actor=self.owner, store=self.store, name="گوشی", category=self.category
        )

    def put(self, specs):
        return set_product_specs(
            actor=self.owner, store=self.store, product=self.product, specs=specs
        )

    def values(self, attribute):
        return list(self.product.spec_values.filter(attribute=attribute))

    def set_status(self, status):
        CatalogProduct.objects.filter(pk=self.product.pk).update(status=status)

    def make_ready(self):
        """واحد را پر می‌کند تا فقط شرط‌های مورد آزمون کم باشند."""
        CatalogProduct.objects.filter(pk=self.product.pk).update(unit=make_unit())
        self.product.refresh_from_db()

    def require(self, attribute, **kwargs):
        CategoryAttribute.objects.filter(
            category=self.category, attribute=attribute
        ).update(is_required=True, **kwargs)

    def approve(self):
        return approve_product(actor=self.admin, product=self.product)


class SetSpecsTests(SpecTestBase):
    def test_select_value(self):
        self.put({self.os: self.android})
        rows = self.values(self.os)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].option_id, self.android.pk)

    def test_multi_select_values(self):
        self.put({self.features: [self.nfc, self.wifi]})
        options = {row.option_id for row in self.values(self.features)}
        self.assertEqual(options, {self.nfc.pk, self.wifi.pk})

    def test_number_value(self):
        self.put({self.screen: Decimal("6.7")})
        rows = self.values(self.screen)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].value_number, Decimal("6.7"))

    def test_boolean_false_is_stored(self):
        self.put({self.five_g: False})
        rows = self.values(self.five_g)
        self.assertEqual(len(rows), 1)
        self.assertIs(rows[0].value_boolean, False)

    def test_text_value_normalized(self):
        self.put({self.note: "  گارانتی  "})
        self.assertEqual(self.values(self.note)[0].value_text, "گارانتی")

    def test_none_clears_value(self):
        self.put({self.os: self.android})
        self.put({self.os: None})
        self.assertEqual(self.values(self.os), [])

    def test_empty_text_clears_value(self):
        self.put({self.note: "متن"})
        self.put({self.note: "   "})
        self.assertEqual(self.values(self.note), [])

    def test_other_attributes_untouched(self):
        self.put({self.screen: Decimal("6.7")})
        self.put({self.five_g: True})
        self.assertEqual(len(self.values(self.screen)), 1)
        self.assertEqual(len(self.values(self.five_g)), 1)

    def test_multi_select_is_replaced(self):
        self.put({self.features: [self.nfc, self.wifi]})
        self.put({self.features: [self.wifi]})
        options = {row.option_id for row in self.values(self.features)}
        self.assertEqual(options, {self.wifi.pk})

    def test_same_values_change_nothing(self):
        specs = {self.screen: Decimal("6.7"), self.five_g: True}
        self.put(specs)
        before = set(self.product.spec_values.values_list("pk", flat=True))
        self.put(specs)
        after = set(self.product.spec_values.values_list("pk", flat=True))
        self.assertEqual(before, after)


class SpecValidationTests(SpecTestBase):
    def test_product_without_category(self):
        product = create_product(actor=self.owner, store=self.store, name="بدون دسته")
        with self.assertRaises(CatalogValidationError):
            set_product_specs(
                actor=self.owner,
                store=self.store,
                product=product,
                specs={self.screen: Decimal("1")},
            )

    def test_variant_role_attribute_rejected(self):
        attribute = make_attribute()
        link(self.category, attribute, VARIANT)
        with self.assertRaises(CatalogValidationError):
            self.put({attribute: make_option(attribute)})

    def test_attribute_outside_category_rejected(self):
        other = make_attribute(value_type=TYPES.NUMBER)
        with self.assertRaises(CatalogValidationError):
            self.put({other: Decimal("1")})

    def test_inactive_option_rejected(self):
        inactive = make_option(self.os, is_active=False)
        with self.assertRaises(CatalogValidationError):
            self.put({self.os: inactive})

    def test_option_of_other_attribute_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.put({self.os: self.nfc})

    def test_wrong_types_rejected(self):
        bad = [
            (self.screen, "abc"),
            (self.screen, True),
            (self.five_g, 1),
            (self.note, 5),
            (self.os, "android"),
            (self.features, self.nfc),
        ]
        for attribute, value in bad:
            with self.subTest(attribute=attribute.code):
                with self.assertRaises(CatalogValidationError):
                    self.put({attribute: value})

    def test_too_many_decimals_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.put({self.screen: Decimal("1.23456")})

    def test_nan_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.put({self.screen: Decimal("NaN")})

    def test_too_large_number_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.put({self.screen: Decimal(10**14)})

    def test_duplicate_options_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.put({self.features: [self.nfc, self.nfc]})


class MissingRequiredSpecsTests(SpecTestBase):
    def test_no_required_specs(self):
        self.assertEqual(missing_required_specs(self.product), [])

    def test_required_without_value(self):
        self.require(self.screen)
        self.assertEqual(missing_required_specs(self.product), [self.screen])

    def test_required_with_value(self):
        self.require(self.screen)
        self.put({self.screen: Decimal("6.7")})
        self.assertEqual(missing_required_specs(self.product), [])

    def test_inactive_link_ignored(self):
        self.require(self.screen, is_active=False)
        self.assertEqual(missing_required_specs(self.product), [])

    def test_required_from_parent_category(self):
        parent = make_category()
        child = make_category(parent=parent)
        required = make_attribute(value_type=TYPES.NUMBER)
        link(parent, required, is_required=True)
        product = create_product(
            actor=self.owner, store=self.store, name="فرزند", category=child
        )
        self.assertEqual(missing_required_specs(product), [required])


class ApproveProductTests(SpecTestBase):
    def test_approve_from_draft_without_brand(self):
        self.make_ready()
        self.approve()
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, CatalogProduct.Status.APPROVED)
        self.assertIsNone(self.product.brand_id)

    def test_approve_from_pending(self):
        self.make_ready()
        self.set_status(CatalogProduct.Status.PENDING)
        self.approve()
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, CatalogProduct.Status.APPROVED)

    def test_missing_category_rejected(self):
        product = create_product(actor=self.owner, store=self.store, name="بدون دسته")
        CatalogProduct.objects.filter(pk=product.pk).update(unit=make_unit())
        with self.assertRaises(CatalogValidationError):
            approve_product(actor=self.admin, product=product)
        product.refresh_from_db()
        self.assertEqual(product.status, CatalogProduct.Status.DRAFT)

    def test_missing_unit_rejected(self):
        CatalogProduct.objects.filter(pk=self.product.pk).update(unit=None)
        with self.assertRaises(CatalogValidationError):
            self.approve()
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, CatalogProduct.Status.DRAFT)

    def test_missing_required_spec_rejected_then_ok(self):
        self.make_ready()
        self.require(self.screen)
        with self.assertRaises(CatalogValidationError):
            self.approve()
        self.put({self.screen: Decimal("6.7")})
        self.approve()
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, CatalogProduct.Status.APPROVED)

    def test_variant_problem_rejected(self):
        self.make_ready()
        create_variant(actor=self.owner, store=self.store, product=self.product)
        with self.assertRaises(CatalogValidationError):
            self.approve()
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, CatalogProduct.Status.DRAFT)

    def test_all_problems_reported_together(self):
        self.make_ready()
        self.require(self.screen)
        create_variant(
            actor=self.owner, store=self.store, product=self.product, name="دوم"
        )
        with self.assertRaises(CatalogValidationError) as cm:
            self.approve()
        message = str(cm.exception.detail)
        self.assertIn(self.screen.name, message)
        self.assertIn("دوم", message)

    def test_already_approved_is_not_logged_again(self):
        self.make_ready()
        self.approve()
        self.approve()
        count = AuditLog.objects.filter(action="catalog.product_approved").count()
        self.assertEqual(count, 1)

    def test_approve_keeps_is_active(self):
        self.make_ready()
        CatalogProduct.objects.filter(pk=self.product.pk).update(is_active=False)
        self.approve()
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)


class SpecAccessTests(SpecTestBase):
    def test_seller_cannot_edit_approved_product(self):
        self.set_status(CatalogProduct.Status.APPROVED)
        with self.assertRaises(ProductNotEditableError):
            self.put({self.screen: Decimal("6.7")})

    def test_admin_can_edit_approved_product(self):
        self.set_status(CatalogProduct.Status.APPROVED)
        set_product_specs(
            actor=self.admin,
            store=None,
            product=self.product,
            specs={self.screen: Decimal("6.7")},
        )
        self.assertEqual(
            ProductSpecValue.objects.filter(product=self.product).count(), 1
        )

    def test_other_store_rejected(self):
        _, other_store = make_store()
        with self.assertRaises(ProductNotEditableError):
            set_product_specs(
                actor=self.owner,
                store=other_store,
                product=self.product,
                specs={self.screen: Decimal("6.7")},
            )


class SpecAuditTests(SpecTestBase):
    def test_specs_change_is_logged(self):
        self.put({self.screen: Decimal("6.7"), self.five_g: True})
        log = AuditLog.objects.get(action="catalog.product_specs_changed")
        self.assertEqual(
            sorted(log.metadata["attributes"]),
            sorted([self.screen.code, self.five_g.code]),
        )

    def test_no_change_is_not_logged(self):
        specs = {self.screen: Decimal("6.7")}
        self.put(specs)
        self.put(specs)
        count = AuditLog.objects.filter(action="catalog.product_specs_changed").count()
        self.assertEqual(count, 1)

    def test_approve_is_logged(self):
        self.make_ready()
        self.approve()
        log = AuditLog.objects.get(action="catalog.product_approved")
        self.assertEqual(log.metadata["previous_status"], CatalogProduct.Status.DRAFT)