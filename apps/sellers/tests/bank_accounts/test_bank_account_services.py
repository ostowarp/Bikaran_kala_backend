import importlib

from django.apps import apps as django_apps
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import NotFound, ValidationError

from apps.access.factories import make_user
from apps.sellers.bank_accounts import services
from apps.sellers.bank_accounts.services import MAX_BANK_ACCOUNTS_PER_SELLER
from apps.sellers.models import (
    Seller,
    SellerBankAccount,
    SellerLegalInfo,
    SellerStatus,
    SellerType,
)
from apps.sellers.profile.services import register_seller
from apps.sellers.validators import is_valid_sheba

SAMPLE_SHEBA = "IR062960000000100324200001"
# مثل یک فایل: اسمش با عدد شروع می‌شود، پس با importlib باز می‌شود
copy_migration = importlib.import_module(
    "apps.sellers.migrations.0005_copy_legal_info_bank_accounts"
)


def make_sheba(n):
    """شبای معتبر می‌سازد: ۲۲ رقم بدنه و دو رقم کنترل (باقی‌مانده بر ۹۷)."""
    body = str(n).zfill(22)
    check = 98 - int(body + "182700") % 97
    return f"IR{check:02d}{body}"


def set_status(seller, status):
    Seller.objects.filter(pk=seller.pk).update(status=status)


def make_seller(status=SellerStatus.INCOMPLETE):
    user = make_user()
    seller = register_seller(
        user=user,
        seller_type=SellerType.PERSONAL,
        name="فروشنده تست",
        phone_number=user.phone_number,
    )
    if status != SellerStatus.INCOMPLETE:
        set_status(seller, status)
    return user, seller


def add(user, seller, n, name="Ali Rezaei"):
    return services.add_bank_account(
        actor=user, seller=seller, holder_name=name, sheba=make_sheba(n)
    )


class ShebaHelperTests(SimpleTestCase):
    def test_sample_sheba_is_valid(self):
        self.assertTrue(is_valid_sheba(SAMPLE_SHEBA))

    def test_made_shebas_are_valid(self):
        for n in range(30):
            with self.subTest(n=n):
                self.assertTrue(is_valid_sheba(make_sheba(n)))


class AddBankAccountTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()

    def test_first_account_becomes_default(self):
        account = add(self.user, self.seller, 1)
        self.assertTrue(account.is_default)
        self.assertEqual(account.seller_id, self.seller.pk)

    def test_second_account_is_not_default(self):
        add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        self.assertFalse(second.is_default)
        defaults = SellerBankAccount.objects.filter(
            seller=self.seller, is_default=True
        )
        self.assertEqual(defaults.count(), 1)

    def test_sheba_and_name_are_cleaned(self):
        raw = "  " + SAMPLE_SHEBA[:4].lower() + " " + SAMPLE_SHEBA[4:] + " "
        account = services.add_bank_account(
            actor=self.user,
            seller=self.seller,
            holder_name="  Ali    Rezaei ",
            sheba=raw,
        )
        self.assertEqual(account.sheba, SAMPLE_SHEBA)
        self.assertEqual(account.holder_name, "Ali Rezaei")

    def test_invalid_sheba_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="Ali",
                sheba="IR062960000000100324200002",
            )
        self.assertIn("sheba", ctx.exception.detail)
        self.assertNotIn("holder_name", ctx.exception.detail)

    def test_empty_holder_name_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="   ",
                sheba=SAMPLE_SHEBA,
            )
        self.assertIn("holder_name", ctx.exception.detail)
        self.assertNotIn("sheba", ctx.exception.detail)

    def test_too_long_holder_name_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="a" * 151,
                sheba=SAMPLE_SHEBA,
            )
        self.assertIn("holder_name", ctx.exception.detail)

    def test_both_errors_are_reported_together(self):
        with self.assertRaises(ValidationError) as ctx:
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="",
                sheba="abc",
            )
        self.assertIn("holder_name", ctx.exception.detail)
        self.assertIn("sheba", ctx.exception.detail)

    def test_rejected_input_creates_nothing(self):
        with self.assertRaises(ValidationError):
            services.add_bank_account(
                actor=self.user,
                seller=self.seller,
                holder_name="Ali",
                sheba="abc",
            )
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_duplicate_sheba_for_same_seller_is_rejected(self):
        add(self.user, self.seller, 1)
        with self.assertRaises(ValidationError) as ctx:
            add(self.user, self.seller, 1)
        self.assertIn("sheba", ctx.exception.detail)
        self.assertEqual(self.seller.bank_accounts.count(), 1)

    def test_same_sheba_for_another_seller_is_allowed(self):
        other_user, other_seller = make_seller()
        add(self.user, self.seller, 1)
        other = add(other_user, other_seller, 1)
        self.assertTrue(other.is_default)

    def test_limit_is_five_accounts(self):
        for n in range(MAX_BANK_ACCOUNTS_PER_SELLER):
            add(self.user, self.seller, n)
        with self.assertRaises(ValidationError) as ctx:
            add(self.user, self.seller, 99)
        self.assertIn("sheba", ctx.exception.detail)
        self.assertEqual(
            self.seller.bank_accounts.count(), MAX_BANK_ACCOUNTS_PER_SELLER
        )

    def test_adding_is_allowed_in_every_seller_status(self):
        # پنج وضعیت داریم و سقف پنج حساب است، پس دقیقاً جا می‌شود
        for n, status in enumerate(SellerStatus.values):
            with self.subTest(status=status):
                set_status(self.seller, status)
                add(self.user, self.seller, n)
        self.assertEqual(
            self.seller.bank_accounts.count(), len(SellerStatus.values)
        )


class SetDefaultBankAccountTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()

    def test_default_moves_to_chosen_account(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        result = services.set_default_bank_account(
            actor=self.user, account=second
        )
        self.assertTrue(result.is_default)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_choosing_current_default_changes_nothing(self):
        first = add(self.user, self.seller, 1)
        result = services.set_default_bank_account(
            actor=self.user, account=first
        )
        self.assertTrue(result.is_default)
        defaults = SellerBankAccount.objects.filter(
            seller=self.seller, is_default=True
        )
        self.assertEqual(defaults.count(), 1)

    def test_exactly_one_default_after_many_changes(self):
        a = add(self.user, self.seller, 1)
        b = add(self.user, self.seller, 2)
        c = add(self.user, self.seller, 3)
        for chosen in (c, a, b, a):
            with self.subTest(chosen=chosen.pk):
                services.set_default_bank_account(
                    actor=self.user, account=chosen
                )
                defaults = list(
                    SellerBankAccount.objects.filter(
                        seller=self.seller, is_default=True
                    ).values_list("pk", flat=True)
                )
                self.assertEqual(defaults, [chosen.pk])

    def test_deleted_account_is_not_found(self):
        account = add(self.user, self.seller, 1)
        SellerBankAccount.objects.filter(pk=account.pk).delete()
        with self.assertRaises(NotFound):
            services.set_default_bank_account(actor=self.user, account=account)


class DeleteBankAccountTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()

    def test_non_default_account_can_be_deleted(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        services.delete_bank_account(actor=self.user, account=second)
        self.assertFalse(SellerBankAccount.objects.filter(pk=second.pk).exists())
        first.refresh_from_db()
        self.assertTrue(first.is_default)

    def test_default_account_with_others_cannot_be_deleted(self):
        first = add(self.user, self.seller, 1)
        add(self.user, self.seller, 2)
        with self.assertRaises(ValidationError) as ctx:
            services.delete_bank_account(actor=self.user, account=first)
        self.assertIn("account", ctx.exception.detail)
        self.assertEqual(self.seller.bank_accounts.count(), 2)

    def test_default_can_be_deleted_after_choosing_another(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        services.set_default_bank_account(actor=self.user, account=second)
        services.delete_bank_account(actor=self.user, account=first)
        self.assertEqual(
            list(self.seller.bank_accounts.values_list("pk", flat=True)),
            [second.pk],
        )

    def test_last_account_can_be_deleted_when_incomplete(self):
        account = add(self.user, self.seller, 1)
        services.delete_bank_account(actor=self.user, account=account)
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_last_account_can_be_deleted_when_rejected(self):
        account = add(self.user, self.seller, 1)
        set_status(self.seller, SellerStatus.REJECTED)
        services.delete_bank_account(actor=self.user, account=account)
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_last_account_is_kept_in_other_statuses(self):
        statuses = (
            SellerStatus.PENDING_REVIEW,
            SellerStatus.ACTIVE,
            SellerStatus.SUSPENDED,
        )
        for status in statuses:
            with self.subTest(status=status):
                user, seller = make_seller(status)
                account = add(user, seller, 1)
                with self.assertRaises(ValidationError) as ctx:
                    services.delete_bank_account(actor=user, account=account)
                self.assertIn("account", ctx.exception.detail)
                self.assertEqual(seller.bank_accounts.count(), 1)

    def test_deleted_account_is_not_found(self):
        account = add(self.user, self.seller, 1)
        SellerBankAccount.objects.filter(pk=account.pk).delete()
        with self.assertRaises(NotFound):
            services.delete_bank_account(actor=self.user, account=account)

    def test_first_account_after_deleting_all_is_default(self):
        account = add(self.user, self.seller, 1)
        services.delete_bank_account(actor=self.user, account=account)
        new_account = add(self.user, self.seller, 2)
        self.assertTrue(new_account.is_default)


class BankAccountConstraintTests(TestCase):
    def setUp(self):
        _, self.seller = make_seller()

    def create(self, seller, n, is_default):
        return SellerBankAccount.objects.create(
            seller=seller,
            holder_name="Ali",
            sheba=make_sheba(n),
            is_default=is_default,
        )

    def test_two_defaults_for_one_seller_are_not_allowed(self):
        self.create(self.seller, 1, True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create(self.seller, 2, True)

    def test_same_sheba_twice_for_one_seller_is_not_allowed(self):
        self.create(self.seller, 1, False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create(self.seller, 1, False)

    def test_each_seller_can_have_own_default(self):
        _, other = make_seller()
        self.create(self.seller, 1, True)
        self.create(other, 2, True)
        self.assertEqual(
            SellerBankAccount.objects.filter(is_default=True).count(), 2
        )

    def test_accounts_are_ordered_by_id(self):
        for n in (5, 3, 4):
            self.create(self.seller, n, False)
        ids = list(self.seller.bank_accounts.values_list("pk", flat=True))
        self.assertEqual(ids, sorted(ids))

    def test_deleting_seller_deletes_accounts(self):
        self.create(self.seller, 1, True)
        self.seller.delete()
        self.assertEqual(SellerBankAccount.objects.count(), 0)


class CopyLegalInfoMigrationTests(TestCase):
    """تابع migration شماره ۰۰۰۵ را مستقیم صدا می‌زنیم.

    این بخش در کامیت ۳ (حذف ستون‌ها از SellerLegalInfo) برداشته می‌شود.
    """

    def setUp(self):
        _, self.seller = make_seller()

    def make_legal_info(self):
        return SellerLegalInfo.objects.create(
            seller=self.seller,
            national_id="0084575948",
            sheba=SAMPLE_SHEBA,
            account_holder_name="Ali Rezaei",
        )

    def test_legal_info_is_copied_to_default_account(self):
        self.make_legal_info()
        copy_migration.copy_bank_accounts(django_apps, None)
        account = SellerBankAccount.objects.get(seller=self.seller)
        self.assertEqual(account.sheba, SAMPLE_SHEBA)
        self.assertEqual(account.holder_name, "Ali Rezaei")
        self.assertTrue(account.is_default)

    def test_running_twice_does_not_duplicate(self):
        self.make_legal_info()
        copy_migration.copy_bank_accounts(django_apps, None)
        copy_migration.copy_bank_accounts(django_apps, None)
        self.assertEqual(self.seller.bank_accounts.count(), 1)

    def test_seller_without_legal_info_gets_no_account(self):
        copy_migration.copy_bank_accounts(django_apps, None)
        self.assertEqual(self.seller.bank_accounts.count(), 0)