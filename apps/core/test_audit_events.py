import json

from django.test import TestCase

from apps.access.factories import PASSWORD, make_store, make_store_role, make_user
from apps.access.members.services import (
    add_store_member,
    deactivate_platform_member,
    deactivate_store_member,
    set_platform_role,
)
from apps.access.models import Role
from apps.access.registry.types import PLATFORM
from apps.access.roles.services import (
    create_store_role,
    delete_store_role,
    update_store_role,
)
from apps.core.models import AuditLog
from apps.invitations.exceptions import InvitationNotPendingError
from apps.invitations.services import (
    accept_invitation_as_new_user,
    accept_invitation_as_user,
    cancel_invitation,
    create_invitation,
    renew_invitation,
)


def logs(action):
    return AuditLog.objects.filter(action=action)


class InvitationAuditTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"products.product.view"})

    def _invite(self, phone="09351234567"):
        return create_invitation(
            store=self.store,
            role=self.role,
            phone_number=phone,
            invited_by=self.owner,
        )

    def test_create_logs_masked_phone_and_no_token(self):
        invitation, raw = self._invite()
        log = logs("invitation.created").get()
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_id, str(invitation.pk))
        self.assertEqual(log.metadata["phone"], "0935***4567")
        self.assertNotIn(raw, json.dumps(log.metadata))

    def test_cancel_logs_actor(self):
        invitation, _ = self._invite()
        cancel_invitation(invitation=invitation, actor=self.owner)
        log = logs("invitation.cancelled").get()
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.target_id, str(invitation.pk))

    def test_failed_cancel_logs_nothing(self):
        invitation, _ = self._invite()
        cancel_invitation(invitation=invitation, actor=self.owner)
        with self.assertRaises(InvitationNotPendingError):
            cancel_invitation(invitation=invitation, actor=self.owner)
        self.assertEqual(logs("invitation.cancelled").count(), 1)

    def test_renew_logs_previous_id(self):
        old, _ = self._invite()
        new, _ = renew_invitation(invitation=old, actor=self.owner)
        log = logs("invitation.renewed").get()
        self.assertEqual(log.target_id, str(new.pk))
        self.assertEqual(log.metadata["previous_invitation_id"], old.pk)

    def test_accept_as_user_logs_accepted_and_member_added(self):
        user = make_user()
        _, raw = self._invite(phone=user.phone_number)
        accept_invitation_as_user(raw_token=raw, user=user)
        accepted = logs("invitation.accepted").get()
        self.assertEqual(accepted.actor, user)
        self.assertEqual(accepted.metadata["role"], self.role.name)
        self.assertEqual(logs("member.added").count(), 1)

    def test_accept_as_new_user_logs_once_and_no_secrets(self):
        _, raw = self._invite()
        accept_invitation_as_new_user(
            raw_token=raw,
            first_name="علی",
            last_name="رضایی",
            password=PASSWORD,
        )
        self.assertEqual(logs("invitation.accepted").count(), 1)
        dumped = json.dumps(list(AuditLog.objects.values_list("metadata", flat=True)))
        self.assertNotIn(raw, dumped)
        self.assertNotIn(PASSWORD, dumped)


class RoleAuditTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def _role(self):
        return create_store_role(
            store=self.store,
            name="Cashier",
            permission_codes={"store.profile.view"},
            actor=self.owner,
        )

    def test_create_logs(self):
        role = self._role()
        log = logs("role.created").get()
        self.assertEqual(log.actor, self.owner)
        self.assertEqual(log.target_id, str(role.pk))
        self.assertIn("store.profile.view", log.metadata["permission_codes"])

    def test_update_logs_name_and_added_codes(self):
        role = self._role()
        update_store_role(
            role=role,
            name="Cashier 2",
            permission_codes={"store.profile.view", "store.profile.update"},
            actor=self.owner,
        )
        log = logs("role.updated").get()
        self.assertEqual(log.metadata["name"], {"old": "Cashier", "new": "Cashier 2"})
        self.assertIn("store.profile.update", log.metadata["added"])

    def test_update_without_change_logs_nothing(self):
        role = self._role()
        update_store_role(role=role, name="Cashier", actor=self.owner)
        self.assertEqual(logs("role.updated").count(), 0)

    def test_delete_logs_with_old_id(self):
        role = self._role()
        old_pk = role.pk
        delete_store_role(role=role, actor=self.owner)
        log = logs("role.deleted").get()
        self.assertEqual(log.target_id, str(old_pk))
        self.assertEqual(log.metadata["name"], "Cashier")
        self.assertFalse(Role.objects.filter(pk=old_pk).exists())


class MemberAuditTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"products.product.view"})
        self.user = make_user()

    def test_add_deactivate_and_reactivate(self):
        add_store_member(
            store=self.store, user=self.user, role=self.role, invited_by=self.owner
        )
        added = logs("member.added").get()
        self.assertEqual(added.metadata["user_id"], self.user.pk)
        self.assertFalse(added.metadata["reactivated"])

        deactivate_store_member(store=self.store, user=self.user, actor=self.owner)
        self.assertEqual(logs("member.deactivated").get().actor, self.owner)

        add_store_member(
            store=self.store, user=self.user, role=self.role, invited_by=self.owner
        )
        self.assertTrue(logs("member.added").first().metadata["reactivated"])

    def test_platform_role_set_and_deactivate(self):
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        role = Role.objects.create(
            scope=PLATFORM, name="Test platform role", is_system=False
        )
        set_platform_role(user=self.user, role=role, actor=admin)
        log = logs("platform.role_set").get()
        self.assertEqual(log.actor, admin)
        self.assertIsNone(log.store_id)

        deactivate_platform_member(user=self.user, actor=admin)
        self.assertEqual(logs("platform.member_deactivated").count(), 1)