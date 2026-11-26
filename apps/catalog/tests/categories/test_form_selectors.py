from django.test import TestCase

from apps.catalog.categories.form_selectors import get_category_form
from apps.catalog.categories.selectors import get_category
from apps.catalog.factories import make_attribute, make_category, make_option
from apps.catalog.models import Attribute, CategoryAttribute

TYPES = Attribute.ValueType
SPEC = CategoryAttribute.Role.SPEC
VARIANT = CategoryAttribute.Role.VARIANT


def link(category, attribute, role=SPEC, **kwargs):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, role=role, **kwargs
    )


def ids(rows):
    return [row["attribute"].pk for row in rows]


def row_of(rows, attribute):
    return next(row for row in rows if row["attribute"].pk == attribute.pk)


class CategoryFormSelectorTests(TestCase):
    def setUp(self):
        self.parent = make_category()
        self.leaf = make_category(parent=self.parent)
        self.ram = make_attribute(value_type=TYPES.SELECT)
        self.color = make_attribute(value_type=TYPES.COLOR)
        self.weight = make_attribute(value_type=TYPES.NUMBER)
        self.note = make_attribute(value_type=TYPES.TEXT)
        self.hidden = make_attribute(value_type=TYPES.BOOLEAN, is_active=False)
        link(self.parent, self.ram)
        link(self.leaf, self.color, VARIANT, is_required=True)
        link(self.leaf, self.weight, is_required=True)
        link(self.leaf, self.note, is_active=False)
        link(self.leaf, self.hidden)
        self.ram_a = make_option(self.ram)
        self.ram_b = make_option(self.ram)
        self.red = make_option(self.color, color_code="#FF0000")
        self.blue = make_option(self.color, color_code="#0000FF")
        self.old = make_option(self.color, is_active=False)

    def form(self):
        return get_category_form(get_category(self.leaf.pk))

    def test_rows_are_split_by_role_and_ordered(self):
        form = self.form()
        self.assertEqual(ids(form["specs"]), [self.ram.pk, self.weight.pk])
        self.assertEqual(ids(form["variants"]), [self.color.pk])

    def test_inactive_link_and_inactive_attribute_are_skipped(self):
        form = self.form()
        shown = ids(form["specs"]) + ids(form["variants"])
        self.assertNotIn(self.note.pk, shown)
        self.assertNotIn(self.hidden.pk, shown)

    def test_only_active_options_in_order(self):
        row = row_of(self.form()["variants"], self.color)
        self.assertEqual([o.pk for o in row["options"]], [self.red.pk, self.blue.pk])
        self.assertEqual(
            [o.color_code for o in row["options"]], ["#FF0000", "#0000FF"]
        )

    def test_options_are_not_mixed_between_attributes(self):
        row = row_of(self.form()["specs"], self.ram)
        self.assertEqual(
            [o.pk for o in row["options"]], [self.ram_a.pk, self.ram_b.pk]
        )

    def test_non_option_types_have_empty_options(self):
        row = row_of(self.form()["specs"], self.weight)
        self.assertEqual(row["options"], [])

    def test_is_required_is_copied(self):
        form = self.form()
        self.assertTrue(row_of(form["variants"], self.color)["is_required"])
        self.assertTrue(row_of(form["specs"], self.weight)["is_required"])
        self.assertFalse(row_of(form["specs"], self.ram)["is_required"])

    def test_category_is_returned(self):
        self.assertEqual(self.form()["category"].pk, self.leaf.pk)

    def test_empty_category_has_empty_lists(self):
        empty = make_category()
        form = get_category_form(get_category(empty.pk))
        self.assertEqual(form["specs"], [])
        self.assertEqual(form["variants"], [])

    def test_query_count_with_options(self):
        category = get_category(self.leaf.pk)
        with self.assertNumQueries(2):
            get_category_form(category)

    def test_query_count_without_option_attributes(self):
        plain = make_category()
        link(plain, self.weight)
        category = get_category(plain.pk)
        with self.assertNumQueries(1):
            get_category_form(category)