"""
تست به‌روزشدن updated_at هنگام تغییر عضویت‌ها.
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import add_member, add_platform_member, make_store
from apps.access.members.services import (
    add_store_member,
    deactivate_platform_member,
    deactivate_store_member,
    set_platform_role,
)
from apps.access.models import PlatformMembership, StoreMembership


def _make_old(model, membership):
    """updated_at را یک روز عقب می‌برد (update کوئری auto_now را اجرا نمی‌کند)."""
    old = timezone.now() - timedelta(days=1)
    model.objects.filter(pk=membership.pk).update(updated_at=old)
    return old


class StoreMembershipUpdatedAtTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.user, self.membership = add_member(
            self.store, {"pos.sale.create"}
        )

    def test_deactivate_refreshes_updated_at(self):
        old = _make_old(StoreMembership, self.membership)
        deactivate_store_member(
            store=self.store, user=self.user, actor=self.owner
        )
        self.membership.refresh_from_db()
        self.assertFalse(self.membership.is_active)
        self.assertGreater(self.membership.updated_at, old)

    def test_reactivation_refreshes_updated_at(self):
        deactivate_store_member(
            store=self.store, user=self.user, actor=self.owner
        )
        old = _make_old(StoreMembership, self.membership)
        add_store_member(
            store=self.store,
            user=self.user,
            role=self.membership.role,
            invited_by=self.owner,
        )
        self.membership.refresh_from_db()
        self.assertTrue(self.membership.is_active)
        self.assertGreater(self.membership.updated_at, old)


class PlatformMembershipUpdatedAtTests(TestCase):
    def setUp(self):
        self.user, self.membership = add_platform_member(set())

    def test_deactivate_refreshes_updated_at(self):
        old = _make_old(PlatformMembership, self.membership)
        deactivate_platform_member(user=self.user)
        self.membership.refresh_from_db()
        self.assertFalse(self.membership.is_active)
        self.assertGreater(self.membership.updated_at, old)

    def test_set_role_refreshes_updated_at(self):
        old = _make_old(PlatformMembership, self.membership)
        set_platform_role(user=self.user, role=self.membership.role)
        self.membership.refresh_from_db()
        self.assertGreater(self.membership.updated_at, old)