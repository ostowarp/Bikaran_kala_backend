"""
تست‌های قبول دعوت‌نامه (کاربر موجود و کاربر تازه) + قفل حذف نقش.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.access.checks import has_store_permission
from apps.access.exceptions import (
    PrivilegeEscalationError,
    RoleInUseError,
)
from apps.access.factories import (
    PASSWORD,
    add_member,
    make_store,
    make_store_role,
    make_user,
)
from apps.access.models import StoreMembership
from apps.access.roles.services import delete_store_role

from .exceptions import (
    AccountAlreadyExistsError,
    InvalidNameError,
    InvalidPasswordError,
    InvitationExpiredError,
    InvitationNotFoundError,
    InvitationNotPendingError,
    InvitationPhoneMismatchError,
)
from .models import Invitation, InvitationStatus
from .services import (
    accept_invitation_as_new_user,
    accept_invitation_as_user,
    cancel_invitation,
    create_invitation,
)

User = get_user_model()
FRESH_PHONE = "09129998877"


class AcceptAsExistingUserTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.update"})
        self.employee = make_user()
        self.invitation, self.raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=self.employee.phone_number,
            invited_by=self.owner,
        )

    def test_accept_creates_active_membership(self):
        inv, membership = accept_invitation_as_user(
            raw_token=self.raw, user=self.employee
        )
        self.assertEqual(inv.status, InvitationStatus.ACCEPTED)
        self.assertEqual(inv.accepted_by, self.employee)
        self.assertIsNotNone(inv.accepted_at)
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.role, self.role)
        self.assertEqual(membership.invited_by, self.owner)
        self.assertTrue(
            has_store_permission(
                self.employee, self.store, "store.profile.update"
            )
        )

    def test_single_use_second_accept_rejected(self):
        accept_invitation_as_user(raw_token=self.raw, user=self.employee)
        with self.assertRaises(InvitationNotPendingError):
            accept_invitation_as_user(raw_token=self.raw, user=self.employee)

    def test_cancelled_invitation_rejected(self):
        cancel_invitation(invitation=self.invitation)
        with self.assertRaises(InvitationNotPendingError):
            accept_invitation_as_user(raw_token=self.raw, user=self.employee)

    def test_expired_invitation_rejected(self):
        Invitation.objects.filter(pk=self.invitation.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(InvitationExpiredError):
            accept_invitation_as_user(raw_token=self.raw, user=self.employee)
        self.assertEqual(StoreMembership.objects.count(), 0)

    def test_unknown_or_empty_token_rejected(self):
        for bad in ("wrong-token", "", None, 123):
            with self.subTest(bad=bad):
                with self.assertRaises(InvitationNotFoundError):
                    accept_invitation_as_user(
                        raw_token=bad, user=self.employee
                    )

    def test_phone_mismatch_rejected(self):
        intruder = make_user()
        with self.assertRaises(InvitationPhoneMismatchError):
            accept_invitation_as_user(raw_token=self.raw, user=intruder)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, InvitationStatus.PENDING)
        self.assertEqual(StoreMembership.objects.count(), 0)

    def test_user_without_phone_rejected(self):
        email_only = User.objects.create_user(
            email="emp@example.com", password=PASSWORD
        )
        with self.assertRaises(InvitationPhoneMismatchError):
            accept_invitation_as_user(raw_token=self.raw, user=email_only)

    def test_old_cancelled_token_does_not_work_after_reinvite(self):
        _, new_raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=self.employee.phone_number,
            invited_by=self.owner,
        )
        with self.assertRaises(InvitationNotPendingError):
            accept_invitation_as_user(raw_token=self.raw, user=self.employee)
        inv, _ = accept_invitation_as_user(
            raw_token=new_raw, user=self.employee
        )
        self.assertEqual(inv.status, InvitationStatus.ACCEPTED)

    def test_reactivates_inactive_membership_with_new_role(self):
        old_role = make_store_role(self.store, {"store.profile.view"})
        old_m = StoreMembership.objects.create(
            store=self.store,
            user=self.employee,
            role=old_role,
            is_active=False,
        )
        _, membership = accept_invitation_as_user(
            raw_token=self.raw, user=self.employee
        )
        self.assertEqual(membership.pk, old_m.pk)
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.role, self.role)

    def test_escalation_rechecked_at_accept_time(self):
        manager, mgr_membership = add_member(
            self.store, {"store.profile.update"}
        )
        candidate = make_user()
        inv, raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=candidate.phone_number,
            invited_by=manager,
        )
        # بین زمان دعوت و زمان قبول، مدیر غیرفعال می‌شود
        mgr_membership.is_active = False
        mgr_membership.save(update_fields=["is_active"])
        with self.assertRaises(PrivilegeEscalationError):
            accept_invitation_as_user(raw_token=raw, user=candidate)
        inv.refresh_from_db()
        self.assertEqual(inv.status, InvitationStatus.PENDING)


class AcceptAsNewUserTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})
        self.invitation, self.raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=FRESH_PHONE,
            invited_by=self.owner,
        )

    def _accept(self, token=None, first="علی", last="رضایی", password=PASSWORD):
        return accept_invitation_as_new_user(
            raw_token=self.raw if token is None else token,
            first_name=first,
            last_name=last,
            password=password,
        )

    def test_creates_user_and_membership(self):
        inv, membership, user = self._accept()
        self.assertEqual(user.phone_number, FRESH_PHONE)
        self.assertEqual(user.first_name, "علی")
        self.assertEqual(user.last_name, "رضایی")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertIsNone(user.phone_verified_at)
        self.assertEqual(inv.status, InvitationStatus.ACCEPTED)
        self.assertEqual(inv.accepted_by, user)
        self.assertEqual(membership.user, user)
        self.assertTrue(membership.is_active)

    def test_existing_account_rejected(self):
        existing = make_user()
        _, raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=existing.phone_number,
            invited_by=self.owner,
        )
        with self.assertRaises(AccountAlreadyExistsError):
            self._accept(token=raw)

    def test_invalid_names_rejected_and_no_user_created(self):
        for first, last in (("", "رضایی"), ("   ", "رضایی"), ("علی", ""), (None, "رضایی")):
            with self.subTest(first=first, last=last):
                with self.assertRaises(InvalidNameError):
                    self._accept(first=first, last=last)
        self.assertFalse(User.objects.filter(phone_number=FRESH_PHONE).exists())

    def test_weak_password_rejected_and_no_user_created(self):
        for bad in ("123", "password", "", None):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidPasswordError):
                    self._accept(password=bad)
        self.assertFalse(User.objects.filter(phone_number=FRESH_PHONE).exists())

    def test_expired_token_creates_no_user(self):
        Invitation.objects.filter(pk=self.invitation.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(InvitationExpiredError):
            self._accept()
        self.assertFalse(User.objects.filter(phone_number=FRESH_PHONE).exists())

    def test_rollback_deletes_new_user_if_accept_step_fails(self):
        manager, mgr_membership = add_member(
            self.store, {"store.profile.view"}
        )
        other_phone = "09127776655"
        _, raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=other_phone,
            invited_by=manager,
        )
        mgr_membership.is_active = False
        mgr_membership.save(update_fields=["is_active"])
        with self.assertRaises(PrivilegeEscalationError):
            self._accept(token=raw)
        # حساب نیمه‌کاره نباید باقی مانده باشد
        self.assertFalse(User.objects.filter(phone_number=other_phone).exists())


class RoleDeleteLockTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"store.profile.view"})

    def test_role_with_pending_invitation_cannot_be_deleted(self):
        create_invitation(
            store=self.store,
            role=self.role,
            phone_number=FRESH_PHONE,
            invited_by=self.owner,
        )
        with self.assertRaises(RoleInUseError):
            delete_store_role(role=self.role)

    def test_role_can_be_deleted_after_invitation_cancelled(self):
        inv, _ = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=FRESH_PHONE,
            invited_by=self.owner,
        )
        cancel_invitation(invitation=inv)
        delete_store_role(role=self.role)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_role_can_be_deleted_when_invitation_accepted_and_member_gone(self):
        emp = make_user()
        _, raw = create_invitation(
            store=self.store,
            role=self.role,
            phone_number=emp.phone_number,
            invited_by=self.owner,
        )
        _, membership = accept_invitation_as_user(raw_token=raw, user=emp)
        # اگر عضو هنوز به این نقش وصل باشد، خود چک عضو جلوی حذف را می‌گیرد؛
        # نقش عضو را عوض می‌کنیم تا فقط سابقهٔ دعوت قبول‌شده روی این نقش بماند
        other_role = make_store_role(self.store, {"store.profile.view"})
        membership.role = other_role
        membership.save(update_fields=["role"])
        delete_store_role(role=self.role)