from django.test import TestCase
from django.urls import reverse

from apps.catalog.brands import services
from apps.catalog.models import BrandRequest
from apps.access.factories import make_store, make_user
from apps.catalog.factories import client_for, items, make_staff


VIEW = "platform.catalog.brand.view"
MANAGE = "platform.catalog.brand.manage"
REQ_VIEW = "platform.catalog.brand_request.view"
REVIEW = "platform.catalog.brand_request.review"


class BrandApiTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.reader = client_for(make_staff([VIEW]))
        self.writer = client_for(make_staff([VIEW, MANAGE]))

    def test_list_requires_view_permission(self):
        nobody = client_for(make_staff([]))
        response = nobody.get(reverse("catalog-brand-list"))
        self.assertEqual(response.status_code, 403)

    def test_create_requires_manage_permission(self):
        response = self.reader.post(
            reverse("catalog-brand-list"), {"name": "الف", "slug": "alef"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_create_returns_201(self):
        response = self.writer.post(
            reverse("catalog-brand-list"),
            {"name": "الف", "slug": "alef"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["slug"], "alef")

    def test_create_duplicate_returns_400(self):
        services.create_brand(actor=self.actor, name="الف", slug="alef")
        response = self.writer.post(
            reverse("catalog-brand-list"),
            {"name": "الف", "slug": "alef-2"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_list_and_filter_by_is_active(self):
        services.create_brand(actor=self.actor, name="فعال", slug="active")
        services.create_brand(
            actor=self.actor, name="غیرفعال", slug="inactive", is_active=False
        )
        response = self.reader.get(reverse("catalog-brand-list") + "?is_active=false")
        names = [row["name"] for row in items(response)]
        self.assertEqual(names, ["غیرفعال"])

    def test_detail_and_patch(self):
        brand = services.create_brand(actor=self.actor, name="الف", slug="alef")
        url = reverse("catalog-brand-detail", args=[brand.pk])
        self.assertEqual(self.reader.get(url).status_code, 200)
        response = self.writer.patch(url, {"name": "ب"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "ب")

    def test_detail_missing_returns_404(self):
        response = self.reader.get(reverse("catalog-brand-detail", args=[999999]))
        self.assertEqual(response.status_code, 404)


class BrandRequestApiTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.owner, self.store = make_store()
        self.req = services.create_brand_request(
            actor=self.owner, store=self.store, proposed_name="درخواستی"
        )
        self.viewer = client_for(make_staff([REQ_VIEW]))
        self.reviewer = client_for(make_staff([REQ_VIEW, REVIEW]))

    def test_list_requires_view_permission(self):
        response = client_for(make_staff([])).get(
            reverse("catalog-brand-request-list")
        )
        self.assertEqual(response.status_code, 403)

    def test_list_filters_by_status(self):
        response = self.viewer.get(
            reverse("catalog-brand-request-list") + "?status=approved"
        )
        self.assertEqual(items(response), [])
        response = self.viewer.get(
            reverse("catalog-brand-request-list") + "?status=pending"
        )
        self.assertEqual(len(items(response)), 1)

    def test_invalid_status_filter_returns_400(self):
        response = self.viewer.get(
            reverse("catalog-brand-request-list") + "?status=nope"
        )
        self.assertEqual(response.status_code, 400)

    def test_detail_returns_200(self):
        url = reverse("catalog-brand-request-detail", args=[self.req.pk])
        response = self.viewer.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")

    def test_approve_requires_review_permission(self):
        url = reverse("catalog-brand-request-approve", args=[self.req.pk])
        response = self.viewer.post(url, {"slug": "ok"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_approve_creates_brand(self):
        url = reverse("catalog-brand-request-approve", args=[self.req.pk])
        response = self.reviewer.post(url, {"slug": "darkhast"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "approved")
        self.assertIsNotNone(response.data["brand"])

    def test_reject_requires_review_permission(self):
        url = reverse("catalog-brand-request-reject", args=[self.req.pk])
        response = self.viewer.post(url, {"reason": "نه"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_reject_requires_reason(self):
        url = reverse("catalog-brand-request-reject", args=[self.req.pk])
        response = self.reviewer.post(url, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_reject_sets_status(self):
        url = reverse("catalog-brand-request-reject", args=[self.req.pk])
        response = self.reviewer.post(url, {"reason": "تکراری"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "rejected")
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, BrandRequest.Status.REJECTED)

    def test_approve_twice_returns_400(self):
        url = reverse("catalog-brand-request-approve", args=[self.req.pk])
        self.reviewer.post(url, {"slug": "bar-aval"}, format="json")
        response = self.reviewer.post(url, {"slug": "bar-dovom"}, format="json")
        self.assertEqual(response.status_code, 400)
