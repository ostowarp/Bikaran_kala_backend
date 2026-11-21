"""
تست‌های ساخت، لغو و تمدید دعوت‌نامه (services.py) با دیتابیس.
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.access.exceptions import (
    InvalidRoleError,
    MemberAlreadyExistsError,
    OwnerCannotBeMemberError,
    PrivilegeEscalationError,
)
from apps.access.factories import (
    add_member,
    make_store,
    make_store_role,
    make_user,
)
from apps.access.models import Role
from apps.access.registry.types import PLATFORM, STORE

from .exceptions import InvalidPhoneError, InvitationNotPendingError
from .models import Invitation, InvitationStatus
from .services import (
    cancel_invitation,
    create_invitation,
    hash_token,
    is_expired,
    renew_invitation,
)

PHONE = "09121112222"
OTHER_PHONE = "09123334444"


class CreateInvitationTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})

    def _create(self, phone=PHONE, role=None, invited_by=None, store=None):
        return create_invitation(
            store=store or self.store,
            role=role or self.role,
            phone_number=phone,
            invited_by=invited_by or self.owner,
        )

    def test_creates_pending_invitation(self):
        invitation, raw = self._create()
        self.assertEqual(invitation.status, InvitationStatus.PENDING)
        self.assertEqual(invitation.phone_number, PHONE)
        self.assertEqual(invitation.store, self.store)
        self.assertEqual(invitation.role, self.role)
        self.assertEqual(invitation.invited_by, self.owner)
        self.assertIsNone(invitation.accepted_by)
        now = timezone.now()
        self.assertGreater(invitation.expires_at, now + timedelta(days=6))
        self.assertLess(invitation.expires_at, now + timedelta(days=8))

    def test_phone_is_normalized(self):
        persian = "\u06f0\u06f9\u06f1\u06f2\u06f1\u06f1\u06f1\u06f2\u06f2\u06f2\u06f2"
        for raw_phone in ("+989121112222", "9121112222", persian):
            with self.subTest(raw_phone=raw_phone):
                invitation, _ = self._create(phone=raw_phone)
                self.assertEqual(invitation.phone_number, PHONE)

    def test_only_hash_is_stored(self):
        invitation, raw = self._create()
        self.assertGreater(len(raw), 20)
        self.assertEqual(len(invitation.token_hash), 64)
        self.assertNotEqual(invitation.token_hash, raw)
        self.assertEqual(invitation.token_hash, hash_token(raw))
        self.assertFalse(Invitation.objects.filter(token_hash=raw).exists())

    def test_each_invitation_has_different_token(self):
        _, raw1 = self._create(phone=PHONE)
        _, raw2 = self._create(phone=OTHER_PHONE)
        self.assertNotEqual(raw1, raw2)

    def test_invalid_phone_rejected(self):
        for bad in ("123", "", "09123", None, 9121112222):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidPhoneError):
                    self._create(phone=bad)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_role_from_other_store_rejected(self):
        _, other_store = make_store()
        other_role = make_store_role(other_store, {"store.profile.view"})
        with self.assertRaises(InvalidRoleError):
            self._create(role=other_role)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_platform_role_rejected(self):
        platform_role = Role.objects.create(
            scope=PLATFORM, store=None, name="نقش پلتفرم دعوت", is_system=False
        )
        with self.assertRaises(InvalidRoleError):
            self._create(role=platform_role)

    def test_preset_role_allowed(self):
        preset = Role.objects.filter(scope=STORE, store__isnull=True).first()
        self.assertIsNotNone(preset)
        invitation, _ = self._create(role=preset)
        self.assertEqual(invitation.role, preset)

    def test_owner_cannot_be_invited(self):
        with self.assertRaises(OwnerCannotBeMemberError):
            self._create(phone=self.owner.phone_number)

    def test_active_member_cannot_be_invited(self):
        member, _ = add_member(self.store, {"store.profile.view"})
        with self.assertRaises(MemberAlreadyExistsError):
            self._create(phone=member.phone_number)

    def test_inactive_member_can_be_invited(self):
        member, membership = add_member(self.store, {"store.profile.view"})
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        invitation, _ = self._create(phone=member.phone_number)
        self.assertEqual(invitation.status, InvitationStatus.PENDING)

    def test_registered_non_member_can_be_invited(self):
        stranger = make_user()
        invitation, _ = self._create(phone=stranger.phone_number)
        self.assertEqual(invitation.phone_number, stranger.phone_number)

    def test_new_invitation_cancels_old_pending(self):
        first, raw1 = self._create()
        second, raw2 = self._create()
        first.refresh_from_db()
        self.assertEqual(first.status, InvitationStatus.CANCELLED)
        self.assertEqual(second.status, InvitationStatus.PENDING)
        self.assertNotEqual(raw1, raw2)
        pending = Invitation.objects.filter(
            store=self.store, phone_number=PHONE, status=InvitationStatus.PENDING
        )
        self.assertEqual(pending.count(), 1)

    def test_same_phone_in_other_store_is_independent(self):
        other_owner, other_store = make_store()
        other_role = make_store_role(other_store, {"store.profile.view"})
        first, _ = self._create()
        second, _ = create_invitation(
            store=other_store,
            role=other_role,
            phone_number=PHONE,
            invited_by=other_owner,
        )
        first.refresh_from_db()
        self.assertEqual(first.status, InvitationStatus.PENDING)
        self.assertEqual(second.status, InvitationStatus.PENDING)

    def test_privilege_escalation_blocked(self):
        manager, _ = add_member(self.store, {"members.member.invite"})
        strong_role = make_store_role(self.store, {"store.profile.update"})
        with self.assertRaises(PrivilegeEscalationError):
            self._create(role=strong_role, invited_by=manager)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_manager_can_invite_with_own_permissions(self):
        manager, _ = add_member(self.store, {"store.profile.update"})
        same_role = make_store_role(self.store, {"store.profile.update"})
        invitation, _ = self._create(role=same_role, invited_by=manager)
        self.assertEqual(invitation.invited_by, manager)


class ExpiryTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})

    def test_fresh_invitation_is_not_expired(self):
        invitation, _ = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )
        self.assertFalse(is_expired(invitation))

    def test_past_invitation_is_expired(self):
        invitation, _ = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )
        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        self.assertTrue(is_expired(invitation))


class CancelInvitationTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})
        self.invitation, _ = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )

    def test_cancel_pending(self):
        result = cancel_invitation(invitation=self.invitation)
        self.assertEqual(result.status, InvitationStatus.CANCELLED)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.CANCELLED)

    def test_cancel_twice_rejected(self):
        cancel_invitation(invitation=self.invitation)
        with self.assertRaises(InvitationNotPendingError):
            cancel_invitation(invitation=self.invitation)

    def test_cancel_accepted_rejected(self):
        self.invitation.status = InvitationStatus.ACCEPTED
        self.invitation.save(update_fields=["status"])
        with self.assertRaises(InvitationNotPendingError):
            cancel_invitation(invitation=self.invitation)

    def test_cancel_expired_pending_is_allowed(self):
        Invitation.objects.filter(pk=self.invitation.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        result = cancel_invitation(invitation=self.invitation)
        self.assertEqual(result.status, InvitationStatus.CANCELLED)

    def test_cancel_frees_slot_for_new_invitation(self):
        cancel_invitation(invitation=self.invitation)
        new, _ = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )
        self.assertEqual(new.status, InvitationStatus.PENDING)


class RenewInvitationTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})
        self.invitation, self.raw = create_invitation(
            store=self.store, role=self.role, phone_number=PHONE,
            invited_by=self.owner,
        )

    def test_renew_creates_new_and_cancels_old(self):
        new, new_raw = renew_invitation(
            invitation=self.invitation, actor=self.owner
        )
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.CANCELLED)
        self.assertNotEqual(new.pk, self.invitation.pk)
        self.assertEqual(new.status, InvitationStatus.PENDING)
        self.assertEqual(new.phone_number, PHONE)
        self.assertEqual(new.role, self.role)
        self.assertEqual(new.store, self.store)
        self.assertNotEqual(new_raw, self.raw)
        self.assertEqual(new.token_hash, hash_token(new_raw))

    def test_renew_expired_pending_gives_fresh_expiry(self):
        Invitation.objects.filter(pk=self.invitation.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        new, _ = renew_invitation(invitation=self.invitation, actor=self.owner)
        self.assertGreater(new.expires_at, timezone.now() + timedelta(days=6))

    def test_renew_cancelled_rejected(self):
        cancel_invitation(invitation=self.invitation)
        with self.assertRaises(InvitationNotPendingError):
            renew_invitation(invitation=self.invitation, actor=self.owner)

    def test_renew_records_actor(self):
        new, _ = renew_invitation(invitation=self.invitation, actor=self.owner)
        self.assertEqual(new.invited_by, self.owner)