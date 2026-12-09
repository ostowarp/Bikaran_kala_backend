from django.test import TestCase

from apps.access.factories import add_member, make_store, make_user
from apps.access.registry.catalog import STORE_CODES
from apps.inventory.tests.stock.api_base import (
    UNAUTHENTICATED,
    details,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.parties.models import Party
from apps.parties.tests.base import make_party


CUSTOMER_VIEW = "customers.customer.view"
CUSTOMER_CREATE = "customers.customer.create"
CUSTOMER_UPDATE = "customers.customer.update"
SUPPLIER_VIEW = "suppliers.supplier.view"
SUPPLIER_CREATE = "suppliers.supplier.create"
SUPPLIER_UPDATE = "suppliers.supplier.update"

REQUIRED_CODES = {
    CUSTOMER_VIEW,
    CUSTOMER_CREATE,
    CUSTOMER_UPDATE,
    SUPPLIER_VIEW,
    SUPPLIER_CREATE,
    SUPPLIER_UPDATE,
}

FIELDS = {
    "id",
    "kind",
    "is_customer",
    "is_supplier",
    "name",
    "phone",
    "note",
    "address",
    "province",
    "city",
    "postal_code",
    "email",
    "website",
    "tags",
    "national_id",
    "birth_date",
    "registration_number",
    "legal_national_id",
    "is_active",
    "created_at",
    "updated_at",
}


def customer_url(store_id):
    return f"/api/v1/stores/{store_id}/customers/"


def detail_url(store_id, party_id):
    return f"{customer_url(store_id)}{party_id}/"


class CustomerApiBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)
        self.url = customer_url(self.store.pk)

    def post(self, data, client=None):
        return (client or self.client).post(
            self.url,
            data,
            format="json",
        )


class CustomerPermissionTests(CustomerApiBase):
    def test_required_permissions_are_in_the_registry(self):
        self.assertTrue(REQUIRED_CODES.issubset(STORE_CODES))

    def test_anonymous_user_is_rejected(self):
        response = client_for().get(self.url)
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        response = client_for(make_user()).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_another_store_owner_gets_404(self):
        other_owner, _ = make_store()
        response = client_for(other_owner).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        response = client_for(user).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_view_permission_allows_list_and_detail(self):
        party = make_party(self.store, "Alice")
        user, _ = add_member(self.store, [CUSTOMER_VIEW])
        client = client_for(user)

        listing = client.get(self.url)
        detail = client.get(detail_url(self.store.pk, party.pk))

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)

    def test_view_only_member_cannot_create(self):
        user, _ = add_member(self.store, [CUSTOMER_VIEW])
        response = self.post(
            {"kind": "person", "name": "Alice"},
            client_for(user),
        )
        self.assertEqual(response.status_code, 403)

    def test_create_permission_also_grants_view(self):
        user, _ = add_member(self.store, [CUSTOMER_CREATE])
        client = client_for(user)

        created = client.post(
            self.url,
            {"kind": "person", "name": "Alice"},
            format="json",
        )
        listing = client.get(self.url)

        self.assertEqual(created.status_code, 201)
        self.assertEqual(listing.status_code, 200)

    def test_missing_store_is_checked_before_invalid_body(self):
        response = self.client.post(
            customer_url(999999),
            {"unknown": "value"},
            format="json",
        )
        self.assertEqual(response.status_code, 404)


class CustomerListTests(CustomerApiBase):
    def test_lists_only_customers_from_this_store(self):
        customer = make_party(self.store, "Alice")
        supplier = make_party(
            self.store,
            "Supplier",
            is_customer=False,
            is_supplier=True,
        )
        _, other_store = make_store()
        foreign = make_party(other_store, "Foreign")

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        ids = {row["id"] for row in response.data["results"]}
        self.assertEqual(ids, {customer.pk})
        self.assertNotIn(supplier.pk, ids)
        self.assertNotIn(foreign.pk, ids)

    def test_list_includes_inactive_customers_by_default(self):
        active = make_party(self.store, "Active")
        inactive = make_party(self.store, "Inactive", is_active=False)

        response = self.client.get(self.url)

        ids = {row["id"] for row in response.data["results"]}
        self.assertEqual(ids, {active.pk, inactive.pk})

    def test_is_active_filter(self):
        active = make_party(self.store, "Active")
        inactive = make_party(self.store, "Inactive", is_active=False)

        on = self.client.get(self.url, {"is_active": "true"})
        off = self.client.get(self.url, {"is_active": "false"})

        self.assertEqual(
            {row["id"] for row in on.data["results"]},
            {active.pk},
        )
        self.assertEqual(
            {row["id"] for row in off.data["results"]},
            {inactive.pk},
        )

    def test_search_and_filters_combine(self):
        company = make_party(
            self.store,
            "Acme",
            kind="company",
            phone="02112345678",
            tags=["wholesale"],
        )
        make_party(self.store, "Other")

        response = self.client.get(
            self.url,
            {
                "search": "0211",
                "kind": "company",
                "tag": "wholesale",
                "is_active": "true",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["id"] for row in response.data["results"]],
            [company.pk],
        )

    def test_response_fields(self):
        make_party(self.store, "Alice")

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data["results"][0]),
            FIELDS,
        )

    def test_pagination(self):
        for name in ("Alice", "Bob", "Carol"):
            make_party(self.store, name)

        response = self.client.get(self.url, {"page_size": 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)

    def test_invalid_and_unknown_filters_get_400(self):
        cases = (
            ({"kind": "other"}, "kind"),
            ({"is_active": "maybe"}, "is_active"),
            ({"tag": "   "}, "tag"),
            ({"sort": "popular"}, "sort"),
        )
        for params, field in cases:
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, details(response))


class CustomerDetailTests(CustomerApiBase):
    def test_shows_customer_with_the_expected_fields(self):
        party = make_party(self.store, "Alice")

        response = self.client.get(
            detail_url(self.store.pk, party.pk)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["id"], party.pk)

    def test_supplier_only_record_gets_404(self):
        party = make_party(
            self.store,
            "Supplier",
            is_customer=False,
            is_supplier=True,
        )

        response = self.client.get(
            detail_url(self.store.pk, party.pk)
        )

        self.assertEqual(response.status_code, 404)

    def test_other_store_record_gets_404(self):
        _, other_store = make_store()
        party = make_party(other_store, "Foreign")

        response = self.client.get(
            detail_url(self.store.pk, party.pk)
        )

        self.assertEqual(response.status_code, 404)

    def test_unknown_record_gets_404(self):
        response = self.client.get(
            detail_url(self.store.pk, 999999)
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_is_not_allowed(self):
        party = make_party(self.store, "Alice")

        response = self.client.delete(
            detail_url(self.store.pk, party.pk)
        )

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Party.objects.filter(pk=party.pk).exists())


class CustomerCreateTests(CustomerApiBase):
    def test_creates_customer_with_default_role_and_fields(self):
        response = self.post(
            {
                "kind": "person",
                "name": "Alice",
                "phone": "09121234567",
                "tags": ["vip"],
            }
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), FIELDS)
        self.assertTrue(response.data["is_customer"])
        self.assertFalse(response.data["is_supplier"])
        self.assertEqual(response.data["phone"], "09121234567")
        self.assertEqual(response.data["tags"], ["vip"])

    def test_create_with_second_role_needs_its_permission(self):
        user, _ = add_member(self.store, [CUSTOMER_CREATE])
        response = self.post(
            {
                "kind": "person",
                "name": "Alice",
                "is_supplier": True,
            },
            client_for(user),
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Party.objects.filter(store=self.store).exists())

    def test_create_with_second_role_when_authorized(self):
        user, _ = add_member(
            self.store,
            [CUSTOMER_CREATE, SUPPLIER_CREATE],
        )
        response = self.post(
            {
                "kind": "person",
                "name": "Alice",
                "is_supplier": True,
            },
            client_for(user),
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_customer"])
        self.assertTrue(response.data["is_supplier"])

    def test_missing_kind_or_name_gets_400(self):
        cases = (
            ({"name": "Alice"}, "kind"),
            ({"kind": "person"}, "name"),
        )
        for data, field in cases:
            with self.subTest(data=data):
                response = self.post(data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, details(response))

    def test_unknown_and_wrong_kind_fields_get_400(self):
        cases = (
            (
                {
                    "kind": "person",
                    "name": "Alice",
                    "unknown": "value",
                },
                "unknown",
            ),
            (
                {
                    "kind": "person",
                    "name": "Alice",
                    "legal_national_id": "10101234567",
                },
                "legal_national_id",
            ),
        )
        for data, field in cases:
            with self.subTest(field=field):
                response = self.post(data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, details(response))

    def test_path_role_cannot_be_switched_off(self):
        response = self.post(
            {
                "kind": "person",
                "name": "Alice",
                "is_customer": False,
                "is_supplier": True,
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("is_customer", details(response))

    def test_role_fields_require_json_booleans(self):
        response = self.post(
            {
                "kind": "person",
                "name": "Alice",
                "is_supplier": "yes",
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("is_supplier", details(response))

    def test_duplicate_national_id_gets_400(self):
        national_id = "1234567891"
        make_party(self.store, "Old", national_id=national_id)

        response = self.post(
            {
                "kind": "person",
                "name": "New",
                "national_id": national_id,
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("national_id", details(response))

    def test_multipart_is_rejected(self):
        response = self.client.post(
            self.url,
            {"kind": "person", "name": "Alice"},
            format="multipart",
        )

        self.assertEqual(response.status_code, 415)