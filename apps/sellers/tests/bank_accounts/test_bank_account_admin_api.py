from django.test import TestCase

from apps.access.factories import make_user
from apps.sellers.tests.bank_accounts.test_bank_account_services import (
    add,
    make_seller,
    make_sheba,
)
from apps.sellers.tests.platform_admin.test_seller_admin_api import (
    APPROVE,
    VIEW,
    client_for,
    make_staff,
)

FIELDS = {"id", "holder_name", "sheba", "is_default", "created_at", "updated_at"}
ANONYMOUS_CODES = (401, 403)


def url_for(seller_id):
    return f"/api/v1/admin/sellers/{seller_id}/bank-accounts/"


class AdminSellerBankAccountApiTests(TestCase):
    def setUp(self):
        self.user, self.seller = make_seller()
        self.staff = make_staff([VIEW])
        self.client = client_for(self.staff)
        self.url = url_for(self.seller.pk)

    def test_staff_sees_accounts_in_id_order(self):
        first = add(self.user, self.seller, 1)
        second = add(self.user, self.seller, 2)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.data]
        self.assertEqual(ids, [first.pk, second.pk])

    def test_admin_sees_full_sheba(self):
        add(self.user, self.seller, 1)
        add(self.user, self.seller, 2)
        response = self.client.get(self.url)
        shebas = [row["sheba"] for row in response.data]
        self.assertEqual(shebas, [make_sheba(1), make_sheba(2)])

    def test_response_has_exact_fields(self):
        add(self.user, self.seller, 1)
        response = self.client.get(self.url)
        self.assertEqual(set(response.data[0]), FIELDS)

    def test_default_flag_is_shown(self):
        add(self.user, self.seller, 1)
        add(self.user, self.seller, 2)
        response = self.client.get(self.url)
        flags = [row["is_default"] for row in response.data]
        self.assertEqual(flags, [True, False])

    def test_only_requested_sellers_accounts_are_shown(self):
        other_user, other_seller = make_seller()
        add(other_user, other_seller, 7)
        mine = add(self.user, self.seller, 1)
        response = self.client.get(self.url)
        ids = [row["id"] for row in response.data]
        self.assertEqual(ids, [mine.pk])

    def test_seller_without_accounts_gets_empty_list(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_unknown_seller_returns_404(self):
        response = self.client.get(url_for(999999))
        self.assertEqual(response.status_code, 404)

    def test_regular_user_gets_403(self):
        add(self.user, self.seller, 1)
        response = client_for(make_user()).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_regular_user_gets_403_even_for_unknown_seller(self):
        response = client_for(make_user()).get(url_for(999999))
        self.assertEqual(response.status_code, 403)

    def test_staff_without_view_permission_gets_403(self):
        add(self.user, self.seller, 1)
        other_staff = make_staff([APPROVE])
        response = client_for(other_staff).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_seller_owner_cannot_use_admin_endpoint(self):
        add(self.user, self.seller, 1)
        response = client_for(self.user).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_anonymous_cannot_use_admin_endpoint(self):
        response = client_for().get(self.url)
        self.assertIn(response.status_code, ANONYMOUS_CODES)

    def test_endpoint_is_read_only(self):
        add(self.user, self.seller, 1)
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.url)
                self.assertEqual(response.status_code, 405)
        self.assertEqual(self.seller.bank_accounts.count(), 1)