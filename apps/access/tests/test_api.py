"""
تست‌های API بخش access (آدرس‌ها، کدهای ۴۰۱/۴۰۳/۴۰۴ و قانون «غریبه ۴۰۴ می‌گیرد»).
"""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import (
    add_member,
    add_platform_member,
    make_store,
    make_store_role,
    make_user,
)
from apps.access.models import Role, StoreMembership
from apps.access.registry.catalog import STORE_CODES, expand_with_required
from apps.access.registry.types import STORE

MANAGER_CODES = {"members.role.manage", "products.product.view"}


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class CatalogApiTests(TestCase):
    def setUp(self):
        self.url = reverse("permission-catalog")
        self.client = client_for(make_user())

    def test_unauthenticated_is_401(self):
        response = client_for().get(self.url)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "not_authenticated")

    def test_store_catalog(self):
        response = self.client.get(self.url, {"scope": "store"})
        self.assertEqual(response.status_code, 200)
        modules = response.json()
        self.assertEqual(len(modules), 15)
        self.assertEqual(sum(len(m["permissions"]) for m in modules), 123)
        self.assertEqual(modules[0]["code"], "store")

    def test_platform_catalog(self):
        response = self.client.get(self.url, {"scope": "platform"})
        self.assertEqual(response.status_code, 200)
        modules = response.json()
        self.assertEqual(len(modules), 12)
        self.assertEqual(sum(len(m["permissions"]) for m in modules), 69)

    def test_default_scope_is_store(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 15)

    def test_invalid_scope_is_400(self):
        response = self.client.get(self.url, {"scope": "bad"})
        self.assertEqual(response.status_code, 400)

    def test_sensitive_flag_is_exposed(self):
        modules = self.client.get(self.url, {"scope": "store"}).json()
        flags = {p["code"]: p["sensitive"] for m in modules for p in m["permissions"]}
        self.assertTrue(flags["pos.sale.void"])
        self.assertFalse(flags["products.product.view"])


class MyPlatformPermissionsApiTests(TestCase):
    def setUp(self):
        self.url = reverse("my-platform-permissions")

    def test_unauthenticated_is_401(self):
        self.assertEqual(client_for().get(self.url).status_code, 401)

    def test_normal_user_gets_empty_list(self):
        response = client_for(make_user()).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"permissions": []})

    def test_platform_member_gets_role_permissions(self):
        user, _ = add_platform_member({"platform.sellers.seller.approve"})
        response = client_for(user).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["permissions"],
            ["platform.sellers.seller.approve", "platform.sellers.seller.view"],
        )


class MembersApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse("store-members", args=[self.store.pk])

    def test_unauthenticated_is_401(self):
        self.assertEqual(client_for().get(self.url).status_code, 401)

    def test_owner_sees_members(self):
        member, _ = add_member(self.store, {"pos.sale.create"})
        response = client_for(self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["user_id"], member.pk)
        self.assertEqual(data[0]["phone_number"], member.phone_number)

    def test_member_with_view_permission(self):
        viewer, _ = add_member(self.store, {"members.member.view"})
        response = client_for(viewer).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_member_without_permission_is_403(self):
        cashier, _ = add_member(self.store, {"pos.sale.create"})
        self.assertEqual(client_for(cashier).get(self.url).status_code, 403)

    def test_outsider_is_404(self):
        self.assertEqual(client_for(make_user()).get(self.url).status_code, 404)

    def test_other_store_members_are_not_visible(self):
        _, other_store = make_store()
        add_member(other_store, {"pos.sale.create"})
        response = client_for(self.owner).get(self.url)
        self.assertEqual(response.json(), [])


class RoleListApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse("store-roles", args=[self.store.pk])

    def test_owner_sees_presets_and_own_roles_only(self):
        own = make_store_role(self.store, {"products.product.view"})
        _, other_store = make_store()
        foreign = make_store_role(other_store, {"products.product.view"})

        response = client_for(self.owner).get(self.url)

        self.assertEqual(response.status_code, 200)
        ids = {r["id"] for r in response.json()}
        self.assertEqual(len(ids), 10)  # ۹ نقش آماده + ۱ نقش اختصاصی
        self.assertIn(own.pk, ids)
        self.assertNotIn(foreign.pk, ids)

    def test_member_with_view_permission(self):
        viewer, _ = add_member(self.store, {"members.role.view"})
        self.assertEqual(client_for(viewer).get(self.url).status_code, 200)

    def test_member_without_permission_is_403(self):
        cashier, _ = add_member(self.store, {"pos.sale.create"})
        self.assertEqual(client_for(cashier).get(self.url).status_code, 403)

    def test_outsider_is_404(self):
        self.assertEqual(client_for(make_user()).get(self.url).status_code, 404)


class RoleCreateApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse("store-roles", args=[self.store.pk])

    def test_owner_creates_role(self):
        response = client_for(self.owner).post(
            self.url,
            {"name": "صندوق‌دار ارشد", "permission_codes": ["pos.sale.void"]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["name"], "صندوق‌دار ارشد")
        self.assertFalse(data["is_system"])
        self.assertEqual(
            data["permissions"], sorted(expand_with_required({"pos.sale.void"}))
        )

    def test_unauthenticated_is_401(self):
        response = client_for().post(
            self.url,
            {"name": "x", "permission_codes": ["products.product.view"]},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_outsider_is_404(self):
        response = client_for(make_user()).post(
            self.url,
            {"name": "x", "permission_codes": ["products.product.view"]},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Role.objects.filter(name="x").exists())

    def test_member_without_manage_is_403(self):
        viewer, _ = add_member(self.store, {"members.role.view"})
        response = client_for(viewer).post(
            self.url,
            {"name": "x", "permission_codes": ["members.role.view"]},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_escalation_is_403(self):
        manager, _ = add_member(self.store, MANAGER_CODES)
        response = client_for(manager).post(
            self.url,
            {"name": "خطرناک", "permission_codes": ["products.product.delete"]},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Role.objects.filter(name="خطرناک").exists())

    def test_unknown_code_is_400(self):
        response = client_for(self.owner).post(
            self.url,
            {"name": "x", "permission_codes": ["bad.code.x"]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_empty_permission_list_is_400(self):
        response = client_for(self.owner).post(
            self.url, {"name": "x", "permission_codes": []}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_or_preset_name_is_400(self):
        client = client_for(self.owner)
        body = {"name": "تکراری", "permission_codes": ["products.product.view"]}
        self.assertEqual(client.post(self.url, body, format="json").status_code, 201)
        self.assertEqual(client.post(self.url, body, format="json").status_code, 400)
        preset_body = {
            "name": "مدیر فروشگاه",
            "permission_codes": ["products.product.view"],
        }
        self.assertEqual(
            client.post(self.url, preset_body, format="json").status_code, 400
        )


class RoleDetailApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"products.product.view"})
        self.preset = Role.objects.get(scope=STORE, store__isnull=True, name="صندوق‌دار")
        self.client = client_for(self.owner)

    def url(self, role):
        return reverse("store-role-detail", args=[self.store.pk, role.pk])

    def test_get_preset(self):
        response = self.client.get(self.url(self.preset))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_system"])

    def test_get_role_of_other_store_is_404(self):
        _, other_store = make_store()
        foreign = make_store_role(other_store, {"products.product.view"})
        self.assertEqual(self.client.get(self.url(foreign)).status_code, 404)

    def test_patch_rename(self):
        response = self.client.patch(
            self.url(self.role), {"name": "نام جدید"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "نام جدید")

    def test_patch_preset_is_403(self):
        response = self.client.patch(
            self.url(self.preset), {"name": "نام دیگر"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_patch_empty_body_is_400(self):
        response = self.client.patch(self.url(self.role), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_patch_escalation_is_403(self):
        manager, _ = add_member(self.store, MANAGER_CODES)
        response = client_for(manager).patch(
            self.url(self.role),
            {"permission_codes": ["products.product.delete"]},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            self.role.permissions.filter(code="products.product.delete").exists()
        )

    def test_delete_own_role(self):
        response = self.client.delete(self.url(self.role))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Role.objects.filter(pk=self.role.pk).exists())

    def test_delete_preset_is_403(self):
        response = self.client.delete(self.url(self.preset))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Role.objects.filter(pk=self.preset.pk).exists())

    def test_delete_role_in_use_is_400(self):
        StoreMembership.objects.create(
            store=self.store, user=make_user(), role=self.role, is_active=True
        )
        response = self.client.delete(self.url(self.role))
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Role.objects.filter(pk=self.role.pk).exists())

    def test_delete_without_manage_is_403(self):
        viewer, _ = add_member(self.store, {"members.role.view"})
        response = client_for(viewer).delete(self.url(self.role))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Role.objects.filter(pk=self.role.pk).exists())


class MyStorePermissionsApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse("store-my-permissions", args=[self.store.pk])

    def test_unauthenticated_is_401(self):
        self.assertEqual(client_for().get(self.url).status_code, 401)

    def test_owner_has_all_store_permissions(self):
        response = client_for(self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["permissions"]), len(STORE_CODES))

    def test_member_sees_own_permissions(self):
        cashier, _ = add_member(self.store, {"pos.sale.create"})
        response = client_for(cashier).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["permissions"],
            sorted(expand_with_required({"pos.sale.create"})),
        )

    def test_outsider_is_404(self):
        self.assertEqual(client_for(make_user()).get(self.url).status_code, 404)

    def test_inactive_member_is_404(self):
        user, membership = add_member(self.store, {"pos.sale.create"})
        membership.is_active = False
        membership.save()
        self.assertEqual(client_for(user).get(self.url).status_code, 404)