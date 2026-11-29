"""تست دسترسی اعضا به فروشگاه (لیست، مشاهده، ویرایش)."""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class StoreMemberAccessTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.other_owner, self.other_store = make_store()
        self.list_url = reverse("store-list-create")
        self.detail_url = reverse("store-detail", kwargs={"pk": self.store.pk})

    def _ids(self, user):
        response = client_for(user).get(self.list_url)
        self.assertEqual(response.status_code, 200)
        return [s["id"] for s in response.json()]

    def test_unauthenticated_is_401(self):
        self.assertEqual(client_for().get(self.list_url).status_code, 401)
        self.assertEqual(client_for().get(self.detail_url).status_code, 401)

    def test_owner_sees_own_store_in_list(self):
        self.assertEqual(self._ids(self.owner), [self.store.pk])

    def test_active_member_sees_store_in_list(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        self.assertEqual(self._ids(member), [self.store.pk])

    def test_inactive_member_does_not_see_store(self):
        member, membership = add_member(self.store, {"store.profile.view"})
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.assertEqual(self._ids(member), [])

    def test_list_excludes_other_stores(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        self.assertNotIn(self.other_store.pk, self._ids(member))

    def test_member_with_view_can_get_detail(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        response = client_for(member).get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], self.store.pk)

    def test_member_without_view_gets_403(self):
        member, _ = add_member(self.store, {"products.product.view"})
        self.assertEqual(client_for(member).get(self.detail_url).status_code, 403)

    def test_outsider_gets_404(self):
        stranger = make_user()
        self.assertEqual(client_for(stranger).get(self.detail_url).status_code, 404)
        response = client_for(stranger).patch(self.detail_url, {"name": "x"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_member_with_update_can_patch(self):
        member, _ = add_member(self.store, {"store.profile.update"})
        response = client_for(member).patch(
            self.detail_url, {"name": "نام تازه"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.store.refresh_from_db()
        self.assertEqual(self.store.name, "نام تازه")

    def test_member_with_view_only_cannot_patch(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        old_name = self.store.name
        response = client_for(member).patch(
            self.detail_url, {"name": "هک"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.store.refresh_from_db()
        self.assertEqual(self.store.name, old_name)

    def test_owner_can_patch(self):
        response = client_for(self.owner).patch(
            self.detail_url, {"name": "نام مالک"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.store.refresh_from_db()
        self.assertEqual(self.store.name, "نام مالک")

    def test_member_cannot_create_store(self):
        member, _ = add_member(self.store, {"store.profile.update"})
        response = client_for(member).post(
            self.list_url,
            {"name": "دزدی", "phone_number": "09121234567"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
