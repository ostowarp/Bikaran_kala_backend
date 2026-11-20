from django.test import TestCase

from apps.core.models import AuditLog

from apps.catalog.categories import services
from apps.catalog.categories.attribute_services import (
    add_category_attribute,
    update_category_attribute,
)
from apps.catalog.exceptions import CatalogValidationError, ImmutableFieldError
from apps.catalog.models import Attribute, Category, CategoryAttribute


def cat(name, slug, parent=None):
    return Category.objects.create(name=name, slug=slug, parent=parent)


def attr(code, value_type="select", **kwargs):
    return Attribute.objects.create(
        code=code, name=code, value_type=value_type, **kwargs
    )


def add(category, attribute, **kwargs):
    return add_category_attribute(
        actor=None, category=category, attribute=attribute, **kwargs
    )


class CategoryAttributeAddTests(TestCase):
    def setUp(self):
        self.root = cat("ریشه", "root")
        self.child = cat("فرزند", "child", self.root)
        self.grand = cat("نوه", "grand", self.child)
        self.color = attr("color", "color")

    def test_add_defaults(self):
        link = add(self.root, self.color)
        self.assertEqual(link.role, "spec")
        self.assertFalse(link.is_required)
        self.assertFalse(link.is_filterable)
        self.assertTrue(link.is_active)

    def test_variant_select_allowed(self):
        link = add(self.root, attr("memory", "select"), role="variant")
        self.assertEqual(link.role, "variant")

    def test_variant_color_allowed(self):
        link = add(self.root, self.color, role="variant")
        self.assertEqual(link.role, "variant")

    def test_variant_rejected_for_other_types(self):
        for value_type in ["text", "number", "boolean", "multi_select"]:
            with self.subTest(value_type=value_type):
                attribute = attr(f"a_{value_type}", value_type)
                with self.assertRaises(CatalogValidationError):
                    add(self.root, attribute, role="variant")

    def test_filterable_rejected_for_text(self):
        with self.assertRaises(CatalogValidationError):
            add(self.root, attr("note", "text"), is_filterable=True)

    def test_filterable_allowed_for_number(self):
        link = add(self.root, attr("weight", "number"), is_filterable=True)
        self.assertTrue(link.is_filterable)

    def test_invalid_role_rejected(self):
        with self.assertRaises(CatalogValidationError):
            add(self.root, self.color, role="other")

    def test_inactive_attribute_rejected(self):
        with self.assertRaises(CatalogValidationError):
            add(self.root, attr("old", "select", is_active=False))

    def test_duplicate_on_same_category_rejected(self):
        add(self.root, self.color)
        with self.assertRaises(CatalogValidationError):
            add(self.root, self.color)

    def test_same_attribute_in_unrelated_categories_allowed(self):
        other = cat("دیگر", "other")
        add(self.root, self.color)
        add(other, self.color)
        self.assertEqual(CategoryAttribute.objects.count(), 2)

    def test_child_cannot_redefine_parent_attribute(self):
        add(self.root, self.color)
        with self.assertRaises(CatalogValidationError):
            add(self.child, self.color)

    def test_grandchild_cannot_redefine_root_attribute(self):
        add(self.root, self.color)
        with self.assertRaises(CatalogValidationError):
            add(self.grand, self.color)

    def test_parent_cannot_add_attribute_child_has(self):
        add(self.child, self.color)
        with self.assertRaises(CatalogValidationError):
            add(self.root, self.color)

    def test_siblings_can_share_attribute(self):
        sibling = cat("هم‌سطح", "sibling", self.root)
        add(self.child, self.color)
        add(sibling, self.color)
        self.assertEqual(CategoryAttribute.objects.count(), 2)

    def test_add_is_logged(self):
        add(self.root, self.color)
        self.assertEqual(
            AuditLog.objects.filter(action="catalog.category_attribute_added").count(), 1
        )


class CategoryAttributeUpdateTests(TestCase):
    def setUp(self):
        self.root = cat("ریشه", "root")
        self.child = cat("فرزند", "child", self.root)
        self.color = attr("color", "color")
        self.link = add(self.root, self.color)

    def update(self, link=None, **changes):
        return update_category_attribute(
            actor=None, link=link or self.link, **changes
        )

    def test_update_is_logged_with_old_and_new(self):
        self.update(is_required=True)
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_required)
        log = AuditLog.objects.get(action="catalog.category_attribute_updated")
        self.assertEqual(log.metadata["changed"]["is_required"], [False, True])

    def test_no_change_no_log(self):
        self.update(is_required=False)
        self.assertFalse(
            AuditLog.objects.filter(action="catalog.category_attribute_updated").exists()
        )

    def test_category_and_attribute_are_immutable(self):
        with self.assertRaises(ImmutableFieldError):
            self.update(category=self.child)
        with self.assertRaises(ImmutableFieldError):
            self.update(attribute=attr("other", "select"))

    def test_unknown_field_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.update(created_at=None)

    def test_text_attribute_cannot_become_variant(self):
        link = add(self.root, attr("note", "text"))
        with self.assertRaises(CatalogValidationError):
            self.update(link, role="variant")

    def test_text_attribute_cannot_become_filterable(self):
        link = add(self.root, attr("note", "text"))
        with self.assertRaises(CatalogValidationError):
            self.update(link, is_filterable=True)

    def test_deactivate_and_reactivate(self):
        self.update(is_active=False)
        self.link.refresh_from_db()
        self.assertFalse(self.link.is_active)
        self.update(is_active=True)
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_active)

    def test_reactivate_with_inactive_attribute_rejected(self):
        self.update(is_active=False)
        Attribute.objects.filter(pk=self.color.pk).update(is_active=False)
        fresh = CategoryAttribute.objects.get(pk=self.link.pk)
        with self.assertRaises(CatalogValidationError):
            self.update(fresh, is_active=True)

    def test_inactive_link_still_blocks_child_redefinition(self):
        self.update(is_active=False)
        with self.assertRaises(CatalogValidationError):
            add(self.child, self.color)


class CategoryMoveAttributeConflictTests(TestCase):
    def setUp(self):
        self.a = cat("الف", "a")
        self.b = cat("ب", "b")
        self.b1 = cat("ب-یک", "b1", self.b)
        self.color = attr("color", "color")
        self.size = attr("size", "select")

    def test_move_blocked_when_moved_category_shares_attribute(self):
        add(self.a, self.color)
        add(self.b, self.color)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=self.b, parent=self.a)

    def test_move_blocked_when_subtree_shares_attribute(self):
        add(self.a, self.color)
        add(self.b1, self.color)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=self.b, parent=self.a)

    def test_move_allowed_when_no_conflict(self):
        add(self.a, self.color)
        add(self.b, self.size)
        services.update_category(actor=None, category=self.b, parent=self.a)
        self.b.refresh_from_db()
        self.assertEqual(self.b.parent, self.a)