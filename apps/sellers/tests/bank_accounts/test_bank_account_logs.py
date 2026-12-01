from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.core.models import AuditLog
from apps.sellers.bank_accounts import services
from apps.sellers.models import SellerStatus
from apps.sellers.tests.bank_accounts.test_bank_account_services import (
    add,
    make_seller,
    make_sheba,
)

HOLDER = "Ali Rezaei"


def logs(action):
    return AuditLog.objects.filter(action=action).order_by("id")


class BankAccountLogTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()

    def test_add_is_logged_with_ids_only(self):
        account = add(self.user, self.seller, 1)
        entries = logs(services.ADDED)
        self.assertEqual(entries.count(), 1)
        entry = entries.first()
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(
            entry.metadata,
            {
                "seller_id": self.seller.pk,
                "account_id": account.pk,
                "is_default": True,
            },
        )

    def test_add_log_has_no_sheba_or_name(self):
        add(self.user, self.seller, 1)
        text = str(logs(services.ADDED).first().metadata)
        self.assertNotIn(make_sheba(1), text)
        self.assertNotIn(HOLDER, text)

    def test_set_default_is_logged(self):
        add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        services.set_default_bank_account(actor=self.user, account=second)
        entries = logs(services.DEFAULT_CHANGED)
        self.assertEqual(entries.count(), 1)
        entry = entries.first()
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(
            entry.metadata,
            {"seller_id": self.seller.pk, "account_id": second.pk},
        )

    def test_choosing_current_default_writes_no_log(self):
        first = add(self.user, self.seller, 1)
        services.set_default_bank_account(actor=self.user, account=first)
        self.assertEqual(logs(services.DEFAULT_CHANGED).count(), 0)

    def test_delete_is_logged(self):
        account = add(self.user, self.seller, 1)
        account_id = account.pk
        services.delete_bank_account(actor=self.user, account=account)
        entries = logs(services.DELETED)
        self.assertEqual(entries.count(), 1)
        entry = entries.first()
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(
            entry.metadata,
            {
                "seller_id": self.seller.pk,
                "account_id": account_id,
                "was_default": True,
            },
        )

    def test_delete_log_has_no_sheba_or_name(self):
        account = add(self.user, self.seller, 1)
        services.delete_bank_account(actor=self.user, account=account)
        text = str(logs(services.DELETED).first().metadata)
        self.assertNotIn(make_sheba(1), text)
        self.assertNotIn(HOLDER, text)

    def test_failed_add_writes_no_log(self):
        with self.assertRaises(ValidationError):
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="",
                sheba="abc",
            )
        self.assertEqual(logs(services.ADDED).count(), 0)

    def test_blocked_delete_writes_no_log(self):
        user, seller = make_seller(SellerStatus.ACTIVE)
        account = add(user, seller, 1)
        with self.assertRaises(ValidationError):
            services.delete_bank_account(actor=user, account=account)
        self.assertEqual(logs(services.DELETED).count(), 0)