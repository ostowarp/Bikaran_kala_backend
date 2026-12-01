import json

from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog

from apps.sellers.bank_accounts.services import add_bank_account, delete_bank_account
from apps.sellers.exceptions import (
    BankAccountRequiredError,
    InvalidSellerTransitionError,
    LegalInfoIncompleteError,
    LegalInfoLockedError,
    LegalInfoValidationError,
    ReasonRequiredError,
)
from apps.sellers.models import SellerLegalInfo, SellerStatus, SellerType
from apps.sellers.profile.services import (
    change_seller_status,
    register_seller,
    submit_seller_for_review,
    upsert_seller_legal_info,
)

VALID_NATIONAL_ID = "0084575948"
VALID_SHEBA = "IR062960000000100324200001"
VALID_COMPANY_ID = "14001234567"


def make_seller(seller_type=SellerType.PERSONAL):
    user = make_user()
    return register_seller(
        user=user,
        seller_type=seller_type,
        name="فروشنده تست",
        phone_number=user.phone_number,
    )


def add_account(seller):
    add_bank_account(
        actor=seller.owner,
        seller=seller,
        holder_name="علی رضایی",
        sheba=VALID_SHEBA,
    )


class LegalInfoServiceTests(TestCase):
    def test_personal_seller_saves_and_normalizes_legal_info(self):
        seller = make_seller(SellerType.PERSONAL)
        info = upsert_seller_legal_info(
            seller=seller,
            national_id="۰۰۸۴۵۷۵۹۴۸",
        )
        self.assertEqual(info.national_id, VALID_NATIONAL_ID)
        self.assertEqual(info.company_name, "")

        # کد ملی هرگز وارد لاگ نمی‌شود
        dumped = json.dumps(list(AuditLog.objects.values_list("metadata", flat=True)))
        self.assertNotIn(VALID_NATIONAL_ID, dumped)

    def test_business_seller_requires_company_fields(self):
        seller = make_seller(SellerType.BUSINESS)
        with self.assertRaises(LegalInfoValidationError) as ctx:
            upsert_seller_legal_info(
                seller=seller,
                national_id=VALID_NATIONAL_ID,
            )
        self.assertIn("company_name", ctx.exception.errors)
        self.assertIn("company_national_id", ctx.exception.errors)

    def test_business_seller_valid_saves_company_fields(self):
        seller = make_seller(SellerType.BUSINESS)
        info = upsert_seller_legal_info(
            seller=seller,
            national_id=VALID_NATIONAL_ID,
            company_name="شرکت نمونه پارس",
            company_national_id=VALID_COMPANY_ID,
        )
        self.assertEqual(info.company_name, "شرکت نمونه پارس")
        self.assertEqual(info.company_national_id, VALID_COMPANY_ID)

    def test_invalid_national_id_rejected(self):
        seller = make_seller()
        with self.assertRaises(LegalInfoValidationError) as ctx:
            upsert_seller_legal_info(seller=seller, national_id="12345")
        self.assertEqual(set(ctx.exception.errors.keys()), {"national_id"})

    def test_update_overwrites_existing_legal_info(self):
        seller = make_seller(SellerType.BUSINESS)
        upsert_seller_legal_info(
            seller=seller,
            national_id=VALID_NATIONAL_ID,
            company_name="نام اول",
            company_national_id=VALID_COMPANY_ID,
        )
        info = upsert_seller_legal_info(
            seller=seller,
            national_id=VALID_NATIONAL_ID,
            company_name="نام دوم",
            company_national_id=VALID_COMPANY_ID,
        )
        self.assertEqual(info.company_name, "نام دوم")
        self.assertEqual(SellerLegalInfo.objects.filter(seller=seller).count(), 1)

    def test_cannot_submit_without_legal_info(self):
        seller = make_seller()
        with self.assertRaises(LegalInfoIncompleteError):
            submit_seller_for_review(seller=seller)

    def test_submit_locks_legal_info_and_logs_status_change(self):
        seller = make_seller()
        upsert_seller_legal_info(seller=seller, national_id=VALID_NATIONAL_ID)
        add_account(seller)
        updated = submit_seller_for_review(seller=seller)
        self.assertEqual(updated.status, SellerStatus.PENDING_REVIEW)
        with self.assertRaises(LegalInfoLockedError):
            upsert_seller_legal_info(seller=updated, national_id=VALID_NATIONAL_ID)
        log = AuditLog.objects.filter(action="seller.status_changed").get()
        self.assertEqual(log.actor, seller.owner)
        self.assertEqual(log.metadata["new_status"], SellerStatus.PENDING_REVIEW)

    def test_rejected_seller_can_edit_and_resubmit(self):
        seller = make_seller()
        admin = make_user()
        upsert_seller_legal_info(seller=seller, national_id=VALID_NATIONAL_ID)
        add_account(seller)
        submit_seller_for_review(seller=seller)
        change_seller_status(
            seller=seller,
            new_status=SellerStatus.REJECTED,
            reason="مدارک ناقص است",
            actor=admin,
        )
        upsert_seller_legal_info(seller=seller, national_id=VALID_NATIONAL_ID)
        resubmitted = submit_seller_for_review(seller=seller)
        self.assertEqual(resubmitted.status, SellerStatus.PENDING_REVIEW)

    def test_active_seller_cannot_edit_or_resubmit(self):
        seller = make_seller()
        admin = make_user()
        change_seller_status(
            seller=seller,
            new_status=SellerStatus.ACTIVE,
            reason="تأیید حضوری توسط مدیریت",
            actor=admin,
        )
        with self.assertRaises(LegalInfoLockedError):
            upsert_seller_legal_info(
                seller=seller,
                national_id=VALID_NATIONAL_ID,
            )
        with self.assertRaises(InvalidSellerTransitionError):
            change_seller_status(seller=seller, new_status=SellerStatus.PENDING_REVIEW)

        log = AuditLog.objects.filter(action="seller.status_changed").get()
        self.assertTrue(log.metadata["direct_activation"])
        self.assertEqual(log.actor, admin)

    def test_direct_activation_without_reason_fails(self):
        seller = make_seller()
        with self.assertRaises(ReasonRequiredError):
            change_seller_status(seller=seller, new_status=SellerStatus.ACTIVE)


class SubmitNeedsBankAccountTests(TestCase):
    def fill_legal_info(self, seller):
        upsert_seller_legal_info(seller=seller, national_id=VALID_NATIONAL_ID)

    def test_submit_without_bank_account_fails(self):
        seller = make_seller()
        self.fill_legal_info(seller)
        with self.assertRaises(BankAccountRequiredError):
            submit_seller_for_review(seller=seller)
        seller.refresh_from_db()
        self.assertEqual(seller.status, SellerStatus.INCOMPLETE)

    def test_submit_with_legal_info_and_bank_account_succeeds(self):
        seller = make_seller()
        self.fill_legal_info(seller)
        add_account(seller)
        updated = submit_seller_for_review(seller=seller)
        self.assertEqual(updated.status, SellerStatus.PENDING_REVIEW)

    def test_bank_account_alone_is_not_enough(self):
        seller = make_seller()
        add_account(seller)
        with self.assertRaises(LegalInfoIncompleteError):
            submit_seller_for_review(seller=seller)

    def test_rejected_seller_without_bank_account_cannot_resubmit(self):
        seller = make_seller()
        admin = make_user()
        self.fill_legal_info(seller)
        add_account(seller)
        submit_seller_for_review(seller=seller)
        change_seller_status(
            seller=seller,
            new_status=SellerStatus.REJECTED,
            reason="مدارک ناقص است",
            actor=admin,
        )
        delete_bank_account(actor=seller.owner, account=seller.bank_accounts.get())
        with self.assertRaises(BankAccountRequiredError):
            submit_seller_for_review(seller=seller)