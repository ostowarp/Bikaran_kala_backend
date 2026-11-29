from django.test import TestCase
from rest_framework.test import APIClient

from apps.catalog.factories import client_for, items, make_staff
from apps.catalog.models import Category, Unit

URL = "/api/v1/admin/catalog/categories/"
VIEW = "platform.catalog.category.view"
MANAGE = "platform.catalog.category.manage"


def detail(pk):
    return f"{URL}{pk}/"


def error_code(response):
    return response.json()["error"]["code"]


def make_category(name, slug, parent=None, **kwargs):
    return Category.objects.create(name=name, slug=slug, parent=parent, **kwargs)


class CategoryApiPermissionTests(TestCase):
    def test_unauthenticated_rejected(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_other_permission_cannot_list(self):
        client = client_for(make_staff(["platform.catalog.unit.view"]))
        self.assertEqual(client.get(URL).status_code, 403)

    def test_viewer_can_list(self):
        client = client_for(make_staff([VIEW]))
        self.assertEqual(client.get(URL).status_code, 200)

    def test_viewer_cannot_create(self):
        client = client_for(make_staff([VIEW]))
        response = client.post(URL, {"name": "الف", "slug": "a"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Category.objects.count(), 0)

    def test_viewer_cannot_patch_even_unknown_id(self):
        client = client_for(make_staff([VIEW]))
        response = client.patch(detail(999999), {"name": "ب"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_manager_gets_404_for_unknown_id(self):
        client = client_for(make_staff([VIEW, MANAGE]))
        response = client.patch(detail(999999), {"name": "ب"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "catalog_item_not_found")


class CategoryApiCreateTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))

    def post(self, payload):
        return self.client_.post(URL, payload, format="json")

    def test_create_root(self):
        response = self.post({"name": "لوازم دیجیتال", "slug": "digital"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["slug"], "digital")
        self.assertIsNone(response.data["parent_id"])
        self.assertEqual(response.data["depth"], 1)
        self.assertEqual(response.data["children_count"], 0)
        self.assertTrue(response.data["is_effectively_active"])

    def test_create_child(self):
        root = make_category("ریشه", "root")
        response = self.post({"name": "موبایل", "slug": "mobile", "parent_id": root.pk})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["parent_id"], root.pk)
        self.assertEqual(response.data["depth"], 2)

    def test_create_with_all_fields(self):
        unit = Unit.objects.create(code="cat_api_unit", name="واحد")
        response = self.post(
            {
                "name": "لپ‌تاپ",
                "slug": "laptop",
                "icon": "💻",
                "description": "توضیح",
                "sort_order": 5,
                "seo_title": "عنوان",
                "seo_description": "توضیح سئو",
                "seo_keywords": "لپ‌تاپ",
                "noindex": True,
                "show_in_menu": True,
                "is_featured": True,
                "default_unit_id": unit.pk,
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["icon"], "💻")
        self.assertEqual(response.data["sort_order"], 5)
        self.assertTrue(response.data["noindex"])
        self.assertTrue(response.data["show_in_menu"])
        self.assertTrue(response.data["is_featured"])
        self.assertEqual(response.data["default_unit_id"], unit.pk)

    def test_missing_slug_rejected(self):
        self.assertEqual(self.post({"name": "الف"}).status_code, 400)

    def test_invalid_slug_rejected(self):
        response = self.post({"name": "الف", "slug": "My Slug"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_duplicate_slug_rejected(self):
        make_category("الف", "same")
        response = self.post({"name": "ب", "slug": "same"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "code_already_exists")

    def test_unknown_parent_rejected(self):
        response = self.post({"name": "الف", "slug": "a", "parent_id": 999999})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_unknown_default_unit_rejected(self):
        response = self.post({"name": "الف", "slug": "a", "default_unit_id": 999999})
        self.assertEqual(response.status_code, 400)

    def test_fifth_level_allowed(self):
        l1 = make_category("یک", "l1")
        l2 = make_category("دو", "l2", parent=l1)
        l3 = make_category("سه", "l3", parent=l2)
        l4 = make_category("چهار", "l4", parent=l3)
        response = self.post({"name": "پنج", "slug": "l5", "parent_id": l4.pk})
        self.assertEqual(response.data["depth"], 5)

    def test_sixth_level_rejected(self):
        l1 = make_category("یک", "l1")
        l2 = make_category("دو", "l2", parent=l1)
        l3 = make_category("سه", "l3", parent=l2)
        l4 = make_category("چهار", "l4", parent=l3)
        l5 = make_category("پنج", "l5", parent=l4)
        response = self.post({"name": "شش", "slug": "l6", "parent_id": l5.pk})
        self.assertEqual(response.status_code, 400)


class CategoryApiListTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))
        self.root_a = make_category("لوازم دیجیتال", "digital")
        self.root_b = make_category("پوشاک", "clothes", is_active=False)
        self.child = make_category("موبایل", "mobile", parent=self.root_a)

    def slugs(self, query=""):
        response = self.client_.get(URL + query)
        self.assertEqual(response.status_code, 200)
        return {row["slug"] for row in items(response)}

    def test_list_all(self):
        self.assertEqual(self.slugs(), {"digital", "clothes", "mobile"})

    def test_filter_is_active(self):
        self.assertEqual(self.slugs("?is_active=false"), {"clothes"})
        self.assertEqual(self.slugs("?is_active=true"), {"digital", "mobile"})

    def test_filter_root_only(self):
        self.assertEqual(self.slugs("?parent=root"), {"digital", "clothes"})

    def test_filter_by_parent(self):
        self.assertEqual(self.slugs(f"?parent={self.root_a.pk}"), {"mobile"})

    def test_search_by_name_and_slug(self):
        self.assertEqual(self.slugs("?search=موبایل"), {"mobile"})
        self.assertEqual(self.slugs("?search=cloth"), {"clothes"})

    def test_invalid_parent_param_rejected(self):
        self.assertEqual(self.client_.get(URL + "?parent=abc").status_code, 400)

    def test_invalid_is_active_param_rejected(self):
        self.assertEqual(self.client_.get(URL + "?is_active=maybe").status_code, 400)

    def test_children_count_in_list(self):
        response = self.client_.get(URL + "?parent=root")
        counts = {row["slug"]: row["children_count"] for row in items(response)}
        self.assertEqual(counts, {"digital": 1, "clothes": 0})


class CategoryApiDetailTests(TestCase):
    def setUp(self):
        self.client_ = client_for(make_staff([VIEW, MANAGE]))

    def patch(self, pk, payload):
        return self.client_.patch(detail(pk), payload, format="json")

    def test_get_detail(self):
        category = make_category("الف", "a")
        response = self.client_.get(detail(category.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["slug"], "a")

    def test_get_unknown_returns_404(self):
        self.assertEqual(self.client_.get(detail(999999)).status_code, 404)

    def test_effective_active_follows_parent(self):
        parent = make_category("والد", "parent", is_active=False)
        child = make_category("فرزند", "child", parent=parent)
        response = self.client_.get(detail(child.pk))
        self.assertTrue(response.data["is_active"])
        self.assertFalse(response.data["is_effectively_active"])
        self.assertEqual(response.data["depth"], 2)

    def test_patch_name(self):
        category = make_category("قدیم", "a")
        response = self.patch(category.pk, {"name": "جدید"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "جدید")

    def test_patch_move_parent(self):
        a = make_category("الف", "a")
        b = make_category("ب", "b")
        child = make_category("فرزند", "child", parent=a)
        response = self.patch(child.pk, {"parent_id": b.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["parent_id"], b.pk)

    def test_patch_move_to_root(self):
        a = make_category("الف", "a")
        child = make_category("فرزند", "child", parent=a)
        response = self.patch(child.pk, {"parent_id": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["parent_id"])
        self.assertEqual(response.data["depth"], 1)

    def test_patch_cycle_rejected(self):
        a = make_category("الف", "a")
        a1 = make_category("الف-یک", "a1", parent=a)
        response = self.patch(a.pk, {"parent_id": a1.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_patch_deactivate(self):
        category = make_category("الف", "a")
        response = self.patch(category.pk, {"is_active": False})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])
        self.assertFalse(response.data["is_effectively_active"])

    def test_patch_slug_clash_rejected(self):
        make_category("الف", "a")
        b = make_category("ب", "b")
        response = self.patch(b.pk, {"slug": "a"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "code_already_exists")

    def test_patch_set_and_clear_default_unit(self):
        unit = Unit.objects.create(code="cat_api_unit", name="واحد")
        category = make_category("الف", "a")
        response = self.patch(category.pk, {"default_unit_id": unit.pk})
        self.assertEqual(response.data["default_unit_id"], unit.pk)
        response = self.patch(category.pk, {"default_unit_id": None})
        self.assertIsNone(response.data["default_unit_id"])