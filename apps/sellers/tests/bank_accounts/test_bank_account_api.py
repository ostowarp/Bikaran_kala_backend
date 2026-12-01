from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.sellers.bank_accounts import services
from apps.sellers.models import SellerBankAccount, SellerStatus
from apps.sellers.tests.bank_accounts.test_bank_account_services import (
    SAMPLE_SHEBA,
    add,
    make_seller,
    make_sheba,
    set_status,
)
from apps.sellers.tests.platform_admin.test_seller_admin_api import client_for

LIST_URL = "/api/v1/sellers/me/bank-accounts/"
# شبای نمونه برای فروشنده این‌طور دیده می‌شود: چهار حرف اول و چهار حرف آخر
MASKED_SAMPLE = "IR06\u20260001"
FIELDS = {"id", "holder_name", "sheba", "is_default", "created_at"}
ANONYMOUS_CODES = (401, 403)


def detail_url(account):
    return f"{LIST_URL}{account.pk}/"


def default_url(account):
    return f"{LIST_URL}{account.pk}/set-default/"


class SellerBankAccountListTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()
        self.client = client_for(self.user)

    def test_list_is_empty_at_first(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_list_returns_own_accounts_in_order(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.data]
        self.assertEqual(ids, [first.pk, second.pk])

    def test_list_hides_other_sellers_accounts(self):
        other_user, other_seller = make_seller()
        add(other_user, other_seller, 7)
        mine = add(self.user, self.seller, 1)
        response = self.client.get(LIST_URL)
        ids = [row["id"] for row in response.data]
        self.assertEqual(ids, [mine.pk])

    def test_list_has_exact_fields(self):
        add(self.user, self.seller, 1)
        response = self.client.get(LIST_URL)
        self.assertEqual(set(response.data[0]), FIELDS)

    def test_list_masks_sheba(self):
        services.add_bank_account(
            actor=self.user,
            seller=self.seller,
            holder_name="Ali",
            sheba=SAMPLE_SHEBA,
        )
        response = self.client.get(LIST_URL)
        self.assertEqual(response.data[0]["sheba"], MASKED_SAMPLE)
        self.assertNotIn(SAMPLE_SHEBA, response.content.decode())

    def test_anonymous_cannot_list(self):
        response = client_for().get(LIST_URL)
        self.assertIn(response.status_code, ANONYMOUS_CODES)

    def test_user_without_seller_gets_404(self):
        response = client_for(make_user()).get(LIST_URL)
        self.assertEqual(response.status_code, 404)


class SellerBankAccountCreateTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()
        self.client = client_for(self.user)

    def post_account(self, **overrides):
        data = {"holder_name": "Ali Rezaei", "sheba": SAMPLE_SHEBA}
        data.update(overrides)
        return self.client.post(LIST_URL, data, format="json")

    def test_create_returns_201_and_masked_sheba(self):
        response = self.post_account()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["sheba"], MASKED_SAMPLE)
        self.assertEqual(response.data["holder_name"], "Ali Rezaei")
        self.assertNotIn(SAMPLE_SHEBA, response.content.decode())
        # در دیتابیس شبای کامل ذخیره شده است
        account = SellerBankAccount.objects.get(seller=self.seller)
        self.assertEqual(account.sheba, SAMPLE_SHEBA)
        self.assertEqual(account.pk, response.data["id"])

    def test_first_account_is_default(self):
        response = self.post_account()
        self.assertTrue(response.data["is_default"])

    def test_second_account_is_not_default(self):
        self.post_account()
        response = self.post_account(sheba=make_sheba(2))
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data["is_default"])

    def test_invalid_sheba_returns_400(self):
        response = self.post_account(sheba="IR062960000000100324200002")
        self.assertEqual(response.status_code, 400)
        self.assertIn(SAMPLE_SHEBA, str(response.data["error"]["details"]["sheba"][0]))
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_missing_holder_name_returns_400(self):
        response = self.client.post(
            LIST_URL, {"sheba": SAMPLE_SHEBA}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("holder_name", response.data["error"]["details"])

    def test_missing_sheba_returns_400(self):
        response = self.client.post(
            LIST_URL, {"holder_name": "Ali"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("sheba", response.data["error"]["details"])

    def test_unknown_field_returns_400(self):
        response = self.post_account(is_default=True)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_duplicate_sheba_returns_400(self):
        self.assertEqual(self.post_account().status_code, 201)
        response = self.post_account()
        self.assertEqual(response.status_code, 400)
        self.assertIn("sheba", response.data["error"]["details"])
        self.assertEqual(self.seller.bank_accounts.count(), 1)

    def test_sixth_account_returns_400(self):
        for n in range(services.MAX_BANK_ACCOUNTS_PER_SELLER):
            add(self.user, self.seller, n)
        response = self.post_account()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.seller.bank_accounts.count(),
            services.MAX_BANK_ACCOUNTS_PER_SELLER,
        )

    def test_seller_in_any_status_can_add(self):
        for n, status in enumerate(SellerStatus.values):
            with self.subTest(status=status):
                set_status(self.seller, status)
                response = self.post_account(sheba=make_sheba(n))
                self.assertEqual(response.status_code, 201)

    def test_anonymous_cannot_create(self):
        response = client_for().post(
            LIST_URL,
            {"holder_name": "Ali", "sheba": SAMPLE_SHEBA},
            format="json",
        )
        self.assertIn(response.status_code, ANONYMOUS_CODES)
        self.assertEqual(SellerBankAccount.objects.count(), 0)

    def test_user_without_seller_gets_404(self):
        response = client_for(make_user()).post(
            LIST_URL,
            {"holder_name": "Ali", "sheba": SAMPLE_SHEBA},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(SellerBankAccount.objects.count(), 0)

    def test_create_writes_log_with_user_as_actor(self):
        response = self.post_account()
        entry = AuditLog.objects.filter(action=services.ADDED).get()
        self.assertEqual(entry.actor, self.user)
        self.assertEqual(entry.metadata["account_id"], response.data["id"])


class SellerBankAccountDeleteTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()
        self.client = client_for(self.user)

    def test_delete_non_default_returns_204(self):
        add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        response = self.client.delete(detail_url(second))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SellerBankAccount.objects.filter(pk=second.pk).exists())

    def test_delete_default_with_others_returns_400(self):
        first = add(self.user, self.seller, 1)
        add(self.user, self.seller, 2)
        response = self.client.delete(detail_url(first))
        self.assertEqual(response.status_code, 400)
        self.assertIn("account", response.data["error"]["details"])
        self.assertTrue(SellerBankAccount.objects.filter(pk=first.pk).exists())

    def test_delete_last_account_when_incomplete_returns_204(self):
        account = add(self.user, self.seller, 1)
        response = self.client.delete(detail_url(account))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.seller.bank_accounts.count(), 0)

    def test_delete_last_account_when_active_returns_400(self):
        account = add(self.user, self.seller, 1)
        set_status(self.seller, SellerStatus.ACTIVE)
        response = self.client.delete(detail_url(account))
        self.assertEqual(response.status_code, 400)
        self.assertIn("account", response.data["error"]["details"])
        self.assertTrue(SellerBankAccount.objects.filter(pk=account.pk).exists())

    def test_delete_unknown_account_returns_404(self):
        response = self.client.delete(f"{LIST_URL}999999/")
        self.assertEqual(response.status_code, 404)

    def test_delete_other_sellers_account_returns_404(self):
        other_user, other_seller = make_seller()
        other_account = add(other_user, other_seller, 1)
        response = self.client.delete(detail_url(other_account))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(
            SellerBankAccount.objects.filter(pk=other_account.pk).exists()
        )

    def test_anonymous_cannot_delete(self):
        account = add(self.user, self.seller, 1)
        response = client_for().delete(detail_url(account))
        self.assertIn(response.status_code, ANONYMOUS_CODES)
        self.assertTrue(SellerBankAccount.objects.filter(pk=account.pk).exists())

    def test_user_without_seller_gets_404(self):
        account = add(self.user, self.seller, 1)
        response = client_for(make_user()).delete(detail_url(account))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SellerBankAccount.objects.filter(pk=account.pk).exists())


class SellerBankAccountDefaultTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()
        self.client = client_for(self.user)

    def test_set_default_moves_default(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        response = self.client.post(default_url(second))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_default"])
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_set_default_response_is_masked(self):
        add(self.user, self.seller, 1)
        second = services.add_bank_account(
            actor=self.user,
            seller=self.seller,
            holder_name="Ali",
            sheba=SAMPLE_SHEBA,
        )
        response = self.client.post(default_url(second))
        self.assertEqual(response.data["sheba"], MASKED_SAMPLE)
        self.assertNotIn(SAMPLE_SHEBA, response.content.decode())

    def test_set_default_on_current_default_returns_200(self):
        first = add(self.user, self.seller, 1)
        response = self.client.post(default_url(first))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_default"])

    def test_set_default_unknown_returns_404(self):
        response = self.client.post(f"{LIST_URL}999999/set-default/")
        self.assertEqual(response.status_code, 404)

    def test_set_default_other_sellers_account_returns_404(self):
        mine = add(self.user, self.seller, 1)
        other_user, other_seller = make_seller()
        add(other_user, other_seller, 1)
        other_second = add(other_user, other_seller, 2)
        response = self.client.post(default_url(other_second))
        self.assertEqual(response.status_code, 404)
        other_second.refresh_from_db()
        mine.refresh_from_db()
        self.assertFalse(other_second.is_default)
        self.assertTrue(mine.is_default)

    def test_anonymous_cannot_set_default(self):
        add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        response = client_for().post(default_url(second))
        self.assertIn(response.status_code, ANONYMOUS_CODES)
        second.refresh_from_db()
        self.assertFalse(second.is_default)

    def test_unsupported_methods_return_405(self):
        account = add(self.user, self.seller, 1)
        cases = (
            (LIST_URL, ("put", "patch", "delete")),
            (detail_url(account), ("get", "put", "patch")),
            (default_url(account), ("get", "put", "patch", "delete")),
        )
        for url, methods in cases:
            for method in methods:
                with self.subTest(url=url, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 405)