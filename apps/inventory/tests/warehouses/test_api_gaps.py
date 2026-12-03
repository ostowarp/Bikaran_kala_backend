from django.test import TestCase

from apps.access.factories import add_platform_member, make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.warehouses import services

from .api_base import client_for, payload
from .base import make_warehouse

VIEW = "platform.inventory.stock.view"
ADJUST = "platform.inventory.stock.adjust"
CENTRAL_URL = "/api/v1/admin/warehouses/"


def central_url(wid, action=""):
    suffix = f"{action}/" if action else ""
    return f"{CENTRAL_URL}{wid}/{suffix}"


def seller_url(store_id, wid=None, action=""):
    url = f"/api/v1/stores/{store_id}/warehouses/"
    if wid is not None:
        url += f"{wid}/"
    if action:
        url += f"{action}/"
    return url


def admin_store_url(store_id, wid=None, action=""):
    url = f"/api/v1/admin/stores/{store_id}/warehouses/"
    if wid is not None:
        url += f"{wid}/"
    if action:
        url += f"{action}/"
    return url


def one_log(action):
    return AuditLog.objects.filter(action=action).get()


class CentralApiGapTests(TestCase):
    def setUp(self):
        self.staff, _ = add_platform_member([VIEW, ADJUST])
        self.client = client_for(self.staff)

    def test_detail_returns_warehouse(self):
        w = make_warehouse(None, "A")
        response = self.client.get(central_url(w.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], w.pk)

    def test_patch_updates_name(self):
        w = make_warehouse(None, "A")
        response = self.client.patch(
            central_url(w.pk), {"name": "Renamed"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        w.refresh_from_db()
        self.assertEqual(w.name, "Renamed")

    def test_set_default_moves_default(self):
        a = make_warehouse(None, "A", is_default=True)
        b = make_warehouse(None, "B")
        response = self.client.post(central_url(b.pk, "set-default"))
        self.assertEqual(response.status_code, 200)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertFalse(a.is_default)
        self.assertTrue(b.is_default)

    def test_activate_inactive_warehouse(self):
        make_warehouse(None, "A", is_default=True)
        b = make_warehouse(None, "B", is_active=False)
        response = self.client.post(central_url(b.pk, "activate"))
        self.assertEqual(response.status_code, 200)
        b.refresh_from_db()
        self.assertTrue(b.is_active)

    def test_deactivate_non_default_warehouse(self):
        make_warehouse(None, "A", is_default=True)
        b = make_warehouse(None, "B")
        response = self.client.post(central_url(b.pk, "deactivate"))
        self.assertEqual(response.status_code, 200)
        b.refresh_from_db()
        self.assertFalse(b.is_active)

    def test_superuser_without_membership_can_create(self):
        user = make_user()
        user.is_superuser = True
        user.save()
        response = client_for(user).post(
            CENTRAL_URL, payload(name="Root"), format="json"
        )
        self.assertEqual(response.status_code, 201)


class ApiLogGapTests(TestCase):
    def test_central_create_log_has_no_store(self):
        staff, _ = add_platform_member([VIEW, ADJUST])
        response = client_for(staff).post(
            CENTRAL_URL, payload(name="Central"), format="json"
        )
        self.assertEqual(response.status_code, 201)
        log = one_log(services.CREATED)
        self.assertEqual(log.actor_id, staff.pk)
        self.assertIsNone(log.store_id)

    def test_seller_create_log_has_actor_and_store(self):
        owner, store = make_store()
        response = client_for(owner).post(
            seller_url(store.pk), payload(), format="json"
        )
        self.assertEqual(response.status_code, 201)
        log = one_log(services.CREATED)
        self.assertEqual(log.actor_id, owner.pk)
        self.assertEqual(log.store_id, store.pk)

    def test_admin_store_patch_log_has_admin_and_store(self):
        _, store = make_store()
        w = make_warehouse(store, "Main")
        staff, _ = add_platform_member([VIEW, ADJUST])
        response = client_for(staff).patch(
            admin_store_url(store.pk, w.pk), {"name": "Edited"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        log = one_log(services.UPDATED)
        self.assertEqual(log.actor_id, staff.pk)
        self.assertEqual(log.store_id, store.pk)
        self.assertEqual(log.target_id, str(w.pk))


class SellerDeactivateGapTests(TestCase):
    def test_owner_deactivates_non_default_warehouse(self):
        owner, store = make_store()
        make_warehouse(store, "A", is_default=True)
        b = make_warehouse(store, "B")
        response = client_for(owner).post(seller_url(store.pk, b.pk, "deactivate"))
        self.assertEqual(response.status_code, 200)
        b.refresh_from_db()
        self.assertFalse(b.is_active)


class AdminStoreGapTests(TestCase):
    def setUp(self):
        _, self.store = make_store()
        self.w = make_warehouse(self.store, "Main")
        self.staff, _ = add_platform_member([VIEW, ADJUST])
        self.client = client_for(self.staff)

    def test_admin_cannot_use_action_urls_on_seller_warehouse(self):
        for action in ("set-default", "activate", "deactivate"):
            with self.subTest(action=action):
                response = self.client.post(
                    admin_store_url(self.store.pk, self.w.pk, action)
                )
                self.assertEqual(response.status_code, 404)

    def test_no_permission_on_unknown_store_gets_403_not_404(self):
        user, _ = add_platform_member([])
        response = client_for(user).get(admin_store_url(999999))
        self.assertEqual(response.status_code, 403)