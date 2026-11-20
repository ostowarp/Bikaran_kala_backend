from django.test import TestCase
from rest_framework.test import APIClient

from apps.catalog.factories import client_for, items, make_staff
from apps.catalog.models import Attribute, Category, CategoryAttribute

VIEW = "platform.catalog.category.view"
MANAGE = "platform.catalog.category.manage"


def base(category_id):
    return f"/api/v1/admin/catalog/categories/{category_id}/attributes/"


def detail(category_id, link_id):
    return f"{base(category_id)}{link_id}/"


def effective(category_id):
    return f"/api/v1/admin/catalog/categories/{category_id}/effective-attributes/"


def error_code(response):
    return response.json()["error"]["code"]


def cat(name, slug, parent=None):
    return Category.objects.create(name=name, slug=slug, parent=parent)


def attr(code, value_type="select", **kwargs):
    return Attribute.objects.create(
        code=code, name=code, value_type=value_type, **kwargs
    )


def make_link(category, attribute, **kwargs):
    return CategoryAttribute.objects.create(
        category=category, attribute=attribute, **kwargs
    )


class CategoryAttributeApiPermissionTests(TestCase):
    def setUp(self):
        self.root = cat("ریشه", "root")

    def test_unauthenticated_rejected(self):
        self.assertEqual(APIClient().get(base(self.root.pk)).status_code, 401)

    def test_other_permission_cannot_list(self):
        client = client_for(make_staff(["platform.catalog.unit.view"]))
        self.assertEqual(client.get(base(self.root.pk)).status_code, 403)

    def test_viewer_can_list(self):
        client = client_for(make_staff([VIEW]))
        self.assertEqual(client.get(base(self.root.pk)).status_code, 200)

    def test_viewer_cannot_create(self):
        color = attr("color", "color")
        client = client_for(make_staff([VIEW]))
        response = client.post(
            base(self.root.pk), {"attribute_id": color.pk}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CategoryAttribute.objects.count(), 0)

    def test_viewer_cannot_patch_unknown_ids(self):
        client = client_for(make_staff([VIEW]))
        response = client.patch(detail(999999, 999999), {"is_required": True}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_manager_gets_404_for_unknown_category(self):
        client = client_for(make_staff([VIEW, MANAGE]))
        response = client.get(base(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "catalog_item_not_found")

    def test_viewer_can_see_effective(self):
        client = client_for(make_staff([VIEW]))
        self.assertEqual(client.get(effective(self.root.pk)).status_code, 200)

    def test_other_permission_cannot_see_effective(self):
        client = client_for(make_staff(["platform.catalog.attribute.view"]))
        self.assertEqual(client.get(effective(self.root.pk)).status_code, 403)


class CategoryAttributeApiCreateTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))
        self.root = cat("ریشه", "root")
        self.child = cat("فرزند", "child", self.root)
        self.color = attr("color", "color")
        self.memory = attr("memory", "select")

    def post(self, payload, category=None):
        category = category or self.root
        return self.client_.post(base(category.pk), payload, format="json")

    def test_add_link(self):
        response = self.post({"attribute_id": self.color.pk})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["category_id"], self.root.pk)
        self.assertEqual(response.data["attribute"]["code"], "color")
        self.assertEqual(response.data["role"], "spec")
        self.assertTrue(response.data["is_active"])

    def test_add_with_all_fields(self):
        response = self.post(
            {
                "attribute_id": self.memory.pk,
                "role": "variant",
                "is_required": True,
                "is_filterable": True,
                "sort_order": 3,
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["role"], "variant")
        self.assertTrue(response.data["is_required"])
        self.assertTrue(response.data["is_filterable"])
        self.assertEqual(response.data["sort_order"], 3)

    def test_missing_attribute_id_rejected(self):
        self.assertEqual(self.post({}).status_code, 400)

    def test_unknown_attribute_rejected(self):
        response = self.post({"attribute_id": 999999})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_duplicate_rejected(self):
        self.post({"attribute_id": self.color.pk})
        response = self.post({"attribute_id": self.color.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CategoryAttribute.objects.count(), 1)

    def test_child_cannot_redefine_parent_attribute(self):
        self.post({"attribute_id": self.color.pk})
        response = self.post({"attribute_id": self.color.pk}, category=self.child)
        self.assertEqual(response.status_code, 400)

    def test_variant_for_text_rejected(self):
        note = attr("note", "text")
        response = self.post({"attribute_id": note.pk, "role": "variant"})
        self.assertEqual(response.status_code, 400)

    def test_inactive_attribute_rejected(self):
        old = attr("old", "select", is_active=False)
        self.assertEqual(self.post({"attribute_id": old.pk}).status_code, 400)

    def test_unknown_category_returns_404(self):
        response = self.client_.post(
            base(999999), {"attribute_id": self.color.pk}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class CategoryAttributeApiListTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))
        self.root = cat("ریشه", "root")
        self.child = cat("فرزند", "child", self.root)
        self.color = attr("color", "color")
        self.size = attr("size", "select")
        self.weight = attr("weight", "number")
        make_link(self.root, self.color)
        make_link(self.root, self.size, role="variant", is_active=False)
        make_link(self.child, self.weight)

    def codes(self, query="", category=None):
        category = category or self.root
        response = self.client_.get(base(category.pk) + query)
        self.assertEqual(response.status_code, 200)
        return {row["attribute"]["code"] for row in items(response)}

    def test_list_all(self):
        self.assertEqual(self.codes(), {"color", "size"})

    def test_filter_active(self):
        self.assertEqual(self.codes("?is_active=true"), {"color"})

    def test_filter_inactive(self):
        self.assertEqual(self.codes("?is_active=false"), {"size"})

    def test_filter_role(self):
        self.assertEqual(self.codes("?role=variant"), {"size"})

    def test_invalid_is_active_rejected(self):
        response = self.client_.get(base(self.root.pk) + "?is_active=maybe")
        self.assertEqual(response.status_code, 400)

    def test_invalid_role_rejected(self):
        response = self.client_.get(base(self.root.pk) + "?role=other")
        self.assertEqual(response.status_code, 400)

    def test_list_shows_only_own_links(self):
        self.assertEqual(self.codes(category=self.child), {"weight"})


class CategoryAttributeApiDetailTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))
        self.root = cat("ریشه", "root")
        self.other = cat("دیگر", "other")
        self.color = attr("color", "color")
        self.link = make_link(self.root, self.color)

    def patch(self, payload, category=None, link=None):
        category = category or self.root
        link = link or self.link
        return self.client_.patch(detail(category.pk, link.pk), payload, format="json")

    def test_get_detail(self):
        response = self.client_.get(detail(self.root.pk, self.link.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["attribute"]["code"], "color")

    def test_get_link_under_other_category_returns_404(self):
        response = self.client_.get(detail(self.other.pk, self.link.pk))
        self.assertEqual(response.status_code, 404)

    def test_patch_is_required(self):
        response = self.patch({"is_required": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_required"])

    def test_patch_role_variant_for_select(self):
        size = attr("size", "select")
        link = make_link(self.root, size)
        response = self.patch({"role": "variant"}, link=link)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["role"], "variant")

    def test_patch_role_variant_for_text_rejected(self):
        note = attr("note", "text")
        link = make_link(self.root, note)
        response = self.patch({"role": "variant"}, link=link)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_patch_attribute_id_is_immutable(self):
        response = self.patch({"attribute_id": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "immutable_field")

    def test_patch_category_id_is_immutable(self):
        response = self.patch({"category_id": self.other.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "immutable_field")

    def test_patch_deactivate(self):
        response = self.patch({"is_active": False})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_patch_unknown_link_returns_404(self):
        response = self.client_.patch(
            detail(self.root.pk, 999999), {"is_required": True}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class EffectiveAttributesApiTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))
        self.root = cat("ریشه", "root")
        self.child = cat("فرزند", "child", self.root)
        self.grand = cat("نوه", "grand", self.child)
        self.color = attr("color", "color")
        self.size = attr("size", "select")
        self.weight = attr("weight", "number")
        self.root_link = make_link(self.root, self.color, is_required=True)
        make_link(self.child, self.size)
        make_link(self.grand, self.weight)

    def rows(self, category):
        response = self.client_.get(effective(category.pk))
        self.assertEqual(response.status_code, 200)
        return response.data["results"]

    def codes(self, category):
        return [row["attribute"]["code"] for row in self.rows(category)]

    def test_root_has_only_own(self):
        rows = self.rows(self.root)
        self.assertEqual([r["attribute"]["code"] for r in rows], ["color"])
        self.assertFalse(rows[0]["inherited"])

    def test_child_inherits_from_root(self):
        rows = self.rows(self.child)
        self.assertEqual([r["attribute"]["code"] for r in rows], ["color", "size"])
        self.assertEqual([r["inherited"] for r in rows], [True, False])
        self.assertEqual(rows[0]["source_category_slug"], "root")
        self.assertTrue(rows[0]["is_required"])

    def test_grandchild_order_is_root_first(self):
        self.assertEqual(self.codes(self.grand), ["color", "size", "weight"])

    def test_inactive_link_excluded(self):
        self.root_link.is_active = False
        self.root_link.save()
        self.assertEqual(self.codes(self.child), ["size"])

    def test_inactive_attribute_excluded(self):
        Attribute.objects.filter(pk=self.size.pk).update(is_active=False)
        self.assertEqual(self.codes(self.child), ["color"])

    def test_unknown_category_returns_404(self):
        self.assertEqual(self.client_.get(effective(999999)).status_code, 404)