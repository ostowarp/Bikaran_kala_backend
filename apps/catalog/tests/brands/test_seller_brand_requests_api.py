from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.brands import services
from apps.catalog.factories import items
from apps.catalog.models import BrandRequest
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase, _png


def _client(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


class StoreBrandRequestApiTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.store = make_store()
        self.url = reverse("store-brand-request-list", args=[self.store.pk])

    def _payload(self, **extra):
        data = {"proposed_name": "Nike", "logo": _png()}
        data.update(extra)
        return data

    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404_on_list(self):
        response = _client(make_user()).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_stranger_gets_404_on_create_and_nothing_is_saved(self):
        response = _client(make_user()).post(
            self.url, self._payload(), format="multipart"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_unknown_store_returns_404(self):
        url = reverse("store-brand-request-list", args=[999999])
        response = _client(self.owner).get(url)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403_on_list(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = _client(member).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_member_without_permission_gets_403_on_create(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = _client(member).post(self.url, self._payload(), format="multipart")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_view_only_member_can_list_but_not_create(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        api = _client(viewer)
        self.assertEqual(api.get(self.url).status_code, 200)
        response = api.post(self.url, self._payload(), format="multipart")
        self.assertEqual(response.status_code, 403)

    def test_member_with_create_permission_creates_request(self):
        creator, _ = add_member(self.store, {"products.product.create"})
        response = _client(creator).post(self.url, self._payload(), format="multipart")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        saved = BrandRequest.objects.get(pk=response.data["id"])
        self.assertEqual(saved.store, self.store)
        self.assertEqual(saved.requested_by, creator)

    def test_owner_can_create_and_response_hides_staff_fields(self):
        response = _client(self.owner).post(
            self.url,
            self._payload(website="https://nike.com"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["proposed_name"], "Nike")
        self.assertEqual(response.data["website"], "https://nike.com")
        self.assertNotIn("requested_by", response.data)
        self.assertNotIn("reviewed_by", response.data)

    def test_missing_name_returns_400(self):
        response = _client(self.owner).post(self.url, {"logo": _png()}, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_blank_name_returns_400(self):
        response = _client(self.owner).post(
            self.url, self._payload(proposed_name="   "), format="multipart"
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_pending_request_returns_400(self):
        api = _client(self.owner)
        first = api.post(self.url, self._payload(), format="multipart")
        second = api.post(self.url, self._payload(), format="multipart")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(BrandRequest.objects.count(), 1)

    def test_existing_brand_name_returns_400(self):
        services.create_brand(actor=self.owner, name="Nike", slug="nike")
        response = _client(self.owner).post(
            self.url, self._payload(), format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(BrandRequest.objects.count(), 0)

    def test_list_shows_only_requests_of_this_store(self):
        other_owner, other_store = make_store()
        services.create_brand_request(
            actor=self.owner, store=self.store, proposed_name="Mine"
        )
        services.create_brand_request(
            actor=other_owner, store=other_store, proposed_name="Other"
        )
        response = _client(self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        names = [row["proposed_name"] for row in items(response)]
        self.assertEqual(names, ["Mine"])