from django.test import TestCase

from apps.core.models import AuditLog

from apps.catalog.categories import services
from apps.catalog.exceptions import CatalogValidationError, CodeAlreadyExistsError
from apps.catalog.models import Category, Unit


def make(name, slug, parent=None, **kwargs):
    return services.create_category(
        actor=None, name=name, slug=slug, parent=parent, **kwargs
    )


class CategoryCreateTests(TestCase):
    def test_create_root(self):
        category = make("لوازم دیجیتال", "digital")
        self.assertIsNone(category.parent)
        self.assertEqual(category.slug, "digital")

    def test_create_child(self):
        root = make("لوازم دیجیتال", "digital")
        child = make("موبایل", "mobile", parent=root)
        self.assertEqual(child.parent, root)

    def test_defaults(self):
        category = make("لوازم دیجیتال", "digital")
        self.assertTrue(category.is_active)
        self.assertFalse(category.show_in_menu)
        self.assertFalse(category.is_featured)
        self.assertFalse(category.noindex)

    def test_invalid_slugs_rejected(self):
        for bad in ["Digital", "my_cat", "my cat", "موبایل", "-a", "a-", "a--b", ""]:
            with self.subTest(slug=bad):
                with self.assertRaises(CatalogValidationError):
                    make("نام", bad)

    def test_duplicate_slug_rejected(self):
        make("الف", "same-slug")
        with self.assertRaises(CodeAlreadyExistsError):
            make("ب", "same-slug")

    def test_duplicate_name_in_same_parent_rejected(self):
        root = make("ریشه", "root")
        make("موبایل", "mobile", parent=root)
        with self.assertRaises(CatalogValidationError):
            make("موبایل", "mobile-2", parent=root)

    def test_same_name_in_different_parents_allowed(self):
        a = make("الف", "a")
        b = make("ب", "b")
        make("لوازم جانبی", "acc-a", parent=a)
        make("لوازم جانبی", "acc-b", parent=b)
        self.assertEqual(Category.objects.filter(name="لوازم جانبی").count(), 2)

    def test_duplicate_root_name_rejected(self):
        make("ریشه", "root-1")
        with self.assertRaises(CatalogValidationError):
            make("ریشه", "root-2")

    def test_max_depth_is_five(self):
        l1 = make("سطح یک", "l1")
        l2 = make("سطح دو", "l2", parent=l1)
        l3 = make("سطح سه", "l3", parent=l2)
        l4 = make("سطح چهار", "l4", parent=l3)
        l5 = make("سطح پنج", "l5", parent=l4)
        self.assertEqual(l5.parent, l4)
        with self.assertRaises(CatalogValidationError):
            make("سطح شش", "l6", parent=l5)

    def test_inactive_default_unit_rejected(self):
        unit = Unit.objects.create(code="cat_old_unit", name="قدیمی", is_active=False)
        with self.assertRaises(CatalogValidationError):
            make("الف", "a", default_unit=unit)

    def test_empty_name_rejected(self):
        with self.assertRaises(CatalogValidationError):
            make("   ", "empty-name")

    def test_create_is_logged(self):
        make("الف", "a")
        self.assertEqual(
            AuditLog.objects.filter(action="catalog.category_created").count(), 1
        )


class CategoryUpdateTests(TestCase):
    def test_update_name_is_logged_with_old_and_new(self):
        category = make("قدیم", "cat")
        services.update_category(actor=None, category=category, name="جدید")
        category.refresh_from_db()
        self.assertEqual(category.name, "جدید")
        log = AuditLog.objects.get(action="catalog.category_updated")
        self.assertEqual(log.metadata["changed"]["name"], ["قدیم", "جدید"])

    def test_no_change_no_log(self):
        category = make("الف", "a")
        services.update_category(actor=None, category=category, name="الف")
        self.assertFalse(
            AuditLog.objects.filter(action="catalog.category_updated").exists()
        )

    def test_move_to_other_parent(self):
        a = make("الف", "a")
        b = make("ب", "b")
        child = make("فرزند", "child", parent=a)
        services.update_category(actor=None, category=child, parent=b)
        child.refresh_from_db()
        self.assertEqual(child.parent, b)

    def test_move_to_root(self):
        a = make("الف", "a")
        child = make("فرزند", "child", parent=a)
        services.update_category(actor=None, category=child, parent=None)
        child.refresh_from_db()
        self.assertIsNone(child.parent)

    def test_cannot_become_own_parent(self):
        a = make("الف", "a")
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=a, parent=a)

    def test_cannot_move_under_descendant(self):
        a = make("الف", "a")
        a1 = make("الف-یک", "a1", parent=a)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=a, parent=a1)

    def test_move_branch_exceeding_depth_rejected(self):
        a = make("الف", "a")
        a1 = make("الف-یک", "a1", parent=a)
        make("الف-دو", "a2", parent=a1)
        b = make("ب", "b")
        b1 = make("ب-یک", "b1", parent=b)
        b2 = make("ب-دو", "b2", parent=b1)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=a, parent=b2)

    def test_move_leaf_to_depth_five_allowed(self):
        b = make("ب", "b")
        b1 = make("ب-یک", "b1", parent=b)
        b2 = make("ب-دو", "b2", parent=b1)
        b3 = make("ب-سه", "b3", parent=b2)
        c = make("ج", "c")
        services.update_category(actor=None, category=c, parent=b3)
        c.refresh_from_db()
        self.assertEqual(c.parent, b3)

    def test_rename_clash_in_same_parent_rejected(self):
        root = make("ریشه", "root")
        make("الف", "a", parent=root)
        b = make("ب", "b", parent=root)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=b, name="الف")

    def test_slug_clash_rejected(self):
        make("الف", "a")
        b = make("ب", "b")
        with self.assertRaises(CodeAlreadyExistsError):
            services.update_category(actor=None, category=b, slug="a")

    def test_unknown_field_rejected(self):
        a = make("الف", "a")
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=a, created_at=None)

    def test_deactivate_and_activate(self):
        a = make("الف", "a")
        services.update_category(actor=None, category=a, is_active=False)
        a.refresh_from_db()
        self.assertFalse(a.is_active)
        services.update_category(actor=None, category=a, is_active=True)
        a.refresh_from_db()
        self.assertTrue(a.is_active)

    def test_inactive_default_unit_rejected_on_update(self):
        a = make("الف", "a")
        unit = Unit.objects.create(code="cat_old_unit", name="قدیمی", is_active=False)
        with self.assertRaises(CatalogValidationError):
            services.update_category(actor=None, category=a, default_unit=unit)

    def test_clear_default_unit(self):
        unit = Unit.objects.create(code="cat_unit", name="واحد")
        a = make("الف", "a", default_unit=unit)
        services.update_category(actor=None, category=a, default_unit=None)
        a.refresh_from_db()
        self.assertIsNone(a.default_unit)