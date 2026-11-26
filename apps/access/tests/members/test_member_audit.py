"""
تست لاگ حسابرسی تغییر نقش و غیرفعال‌کردن عضو فروشگاه.
"""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.exceptions import (
    CannotChangeOwnMembershipError,
    MemberNotActiveError,
)
from apps.access.factories import add_member, make_store, make_store_role
from apps.access.members.services import (
    change_store_member_role,
    deactivate_store_member,
)
from apps.access.models import StoreMembership
from apps.core.models import AuditLog


def logs(action):
    return AuditLog.objects.filter(action=action)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class MemberRoleChangeAuditTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.user, self.membership = add_member(
            self.store, {"pos.sale.create"}
        )
        self.old_role = self.membership.role
        self.new_role = make_store_role(self.store, {"members.member.view"})

    def test_role_change_logs_old_and_new_role(self):
        change_store_member_role(
            store=self.store,
            user=self.user,
            role=self.new_role,
            actor=self.owner,
        )
        log = logs("member.role_changed").get()
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, self.membership._meta.label_lower)
        self.assertEqual(log.target_id, str(self.membership.pk))
        self.assertEqual(
            log.metadata,
            {
                "user_id": self.user.pk,
                "old_role": self.old_role.name,
                "new_role": self.new_role.name,
            },
        )

    def test_same_role_logs_nothing(self):
        change_store_member_role(
            store=self.store,
            user=self.user,
            role=self.old_role,
            actor=self.owner,
        )
        self.assertEqual(logs("member.role_changed").count(), 0)

    def test_rejected_self_change_logs_nothing(self):
        manager, _ = add_member(self.store, {"members.role.manage"})
        with self.assertRaises(CannotChangeOwnMembershipError):
            change_store_member_role(
                store=self.store,
                user=manager,
                role=self.new_role,
                actor=manager,
            )
        self.assertEqual(logs("member.role_changed").count(), 0)

    def test_inactive_member_change_logs_nothing(self):
        StoreMembership.objects.filter(pk=self.membership.pk).update(
            is_active=False
        )
        with self.assertRaises(MemberNotActiveError):
            change_store_member_role(
                store=self.store,
                user=self.user,
                role=self.new_role,
                actor=self.owner,
            )
        self.assertEqual(logs("member.role_changed").count(), 0)

    def test_api_change_logs_the_requesting_user(self):
        manager, _ = add_member(self.store, {"members.role.manage"})
        url = reverse(
            "store-member-detail", args=[self.store.pk, self.user.pk]
        )
        response = client_for(manager).patch(
            url, {"role_id": self.new_role.pk}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        log = logs("member.role_changed").get()
        self.assertEqual(log.actor, manager)
        self.assertEqual(log.store_id, self.store.pk)


class MemberDeactivateAuditTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.user, self.membership = add_member(
            self.store, {"pos.sale.create"}
        )

    def test_api_deactivate_logs_actor_and_role(self):
        url = reverse(
            "store-member-deactivate", args=[self.store.pk, self.user.pk]
        )
        response = client_for(self.owner).post(url, format="json")
        self.assertEqual(response.status_code, 200)
        log = logs("member.deactivated").get()
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_id, str(self.membership.pk))
        self.assertEqual(
            log.metadata,
            {"user_id": self.user.pk, "role": self.membership.role.name},
        )

    def test_second_deactivate_logs_only_once(self):
        deactivate_store_member(
            store=self.store, user=self.user, actor=self.owner
        )
        deactivate_store_member(
            store=self.store, user=self.user, actor=self.owner
        )
        self.assertEqual(logs("member.deactivated").count(), 1)

    def test_rejected_self_deactivate_logs_nothing(self):
        manager, _ = add_member(self.store, {"members.member.deactivate"})
        with self.assertRaises(CannotChangeOwnMembershipError):
            deactivate_store_member(
                store=self.store, user=manager, actor=manager
            )
        self.assertEqual(logs("member.deactivated").count(), 0)