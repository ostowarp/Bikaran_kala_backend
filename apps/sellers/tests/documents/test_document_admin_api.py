from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.sellers.documents import services as docs
from apps.sellers.models import (
    SellerDocument,
    SellerDocumentStatus,
    SellerDocumentType,
)
from apps.sellers.tests.documents.test_document_services import (
    make_pdf,
    make_png,
    make_seller,
)
from apps.sellers.tests.platform_admin.test_seller_admin_api import make_staff
from apps.stores.tests.base import PrivateMediaTestCase

APPROVED = SellerDocumentStatus.APPROVED
REJECTED = SellerDocumentStatus.REJECTED
PENDING = SellerDocumentStatus.PENDING

DOC_VIEW = "platform.sellers.document.view"
APPROVE = "platform.sellers.seller.approve"
REJECT = "platform.sellers.seller.reject"


def base_url(seller_id):
    return f"/api/v1/admin/sellers/{seller_id}/documents/"


def detail_url(seller_id, document_id):
    return f"{base_url(seller_id)}{document_id}/"


def file_url(seller_id, document_id):
    return f"{detail_url(seller_id, document_id)}file/"


def review_url(seller_id, document_id):
    return f"{detail_url(seller_id, document_id)}review/"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


class AdminSellerDocumentApiTests(PrivateMediaTestCase):
    def setUp(self):
        super().setUp()
        self.user, self.seller = make_seller()
        self.document = self.upload(self.seller)
        self.staff = make_staff([DOC_VIEW, APPROVE, REJECT])
        self.client = client_for(self.staff)

    def upload(self, seller, file=None):
        return docs.upload_document(
            actor=seller.owner,
            seller=seller,
            document_type=SellerDocumentType.NATIONAL_CARD,
            file=file or make_png(),
        )

    def review(self, status, body=None):
        data = {"status": status, **(body or {})}
        return self.client.post(
            review_url(self.seller.pk, self.document.pk), data, format="json"
        )

    # فهرست

    def test_list_shows_documents_with_admin_fields(self):
        response = self.client.get(base_url(self.seller.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data], [self.document.pk])
        self.assertEqual(
            set(response.data[0]),
            {
                "id",
                "document_type",
                "status",
                "reject_reason",
                "reviewed_at",
                "created_at",
                "updated_at",
                "seller_id",
                "reviewed_by_id",
            },
        )
        self.assertEqual(response.data[0]["seller_id"], self.seller.pk)
        self.assertIsNone(response.data[0]["reviewed_by_id"])

    def test_list_only_that_sellers_documents(self):
        _, other = make_seller()
        self.upload(other)
        response = self.client.get(base_url(self.seller.pk))
        self.assertEqual([item["id"] for item in response.data], [self.document.pk])

    def test_list_requires_view_permission(self):
        url = base_url(self.seller.pk)
        self.assertEqual(client_for(make_staff([APPROVE])).get(url).status_code, 403)
        self.assertEqual(client_for(make_user()).get(url).status_code, 403)
        self.assertIn(client_for().get(url).status_code, (401, 403))

    def test_list_unknown_seller_is_404(self):
        response = self.client.get(base_url(999999))
        self.assertEqual(response.status_code, 404)

    # دانلود

    def test_download_file(self):
        document = self.upload(self.seller, file=make_pdf(extra=b"secret"))
        response = self.client.get(file_url(self.seller.pk, document.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Content-Type"], "application/pdf")
        content = b"".join(response.streaming_content)
        self.assertIn(b"secret", content)

    def test_download_requires_view_permission(self):
        staff = client_for(make_staff([APPROVE, REJECT]))
        response = staff.get(file_url(self.seller.pk, self.document.pk))
        self.assertEqual(response.status_code, 403)

    def test_download_with_wrong_seller_in_url_is_404(self):
        _, other = make_seller()
        response = self.client.get(file_url(other.pk, self.document.pk))
        self.assertEqual(response.status_code, 404)

    # تأیید و رد

    def test_approve(self):
        response = self.review("approved")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "approved")
        self.assertEqual(response.data["reviewed_by_id"], self.staff.pk)
        self.assertIsNotNone(response.data["reviewed_at"])
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, APPROVED)

    def test_reject_with_reason(self):
        response = self.review("rejected", {"reason": "تصویر خوانا نیست."})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "rejected")
        self.assertEqual(response.data["reject_reason"], "تصویر خوانا نیست.")

    def test_reject_without_reason_is_400(self):
        response = self.review("rejected")
        self.assertEqual(response.status_code, 400)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, PENDING)

    def test_approve_needs_approve_permission(self):
        self.client = client_for(make_staff([DOC_VIEW, REJECT]))
        response = self.review("approved")
        self.assertEqual(response.status_code, 403)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, PENDING)

    def test_reject_needs_reject_permission(self):
        self.client = client_for(make_staff([DOC_VIEW, APPROVE]))
        response = self.review("rejected", {"reason": "نامعتبر"})
        self.assertEqual(response.status_code, 403)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, PENDING)

    def test_review_again_is_allowed(self):
        self.assertEqual(self.review("approved").status_code, 200)
        response = self.review("rejected", {"reason": "اشتباه تأیید شده بود."})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "rejected")
        response = self.review("approved")
        self.assertEqual(response.data["status"], "approved")
        self.assertEqual(response.data["reject_reason"], "")

    def test_review_with_invalid_status_is_400(self):
        response = self.review("pending")
        self.assertEqual(response.status_code, 400)

    def test_review_with_unknown_field_is_400(self):
        response = self.review("approved", {"seller_id": 5})
        self.assertEqual(response.status_code, 400)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, PENDING)

    def test_review_unknown_document_is_404(self):
        response = self.client.post(
            review_url(self.seller.pk, 999999), {"status": "approved"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    # حذف

    def test_admin_can_delete_approved_document(self):
        docs.review_document(actor=self.staff, document=self.document, status=APPROVED)
        response = self.client.delete(detail_url(self.seller.pk, self.document.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SellerDocument.objects.filter(pk=self.document.pk).exists())

    def test_delete_needs_reject_permission(self):
        staff = client_for(make_staff([DOC_VIEW, APPROVE]))
        response = staff.delete(detail_url(self.seller.pk, self.document.pk))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(SellerDocument.objects.filter(pk=self.document.pk).exists())

    def test_regular_user_cannot_review_or_delete(self):
        owner = client_for(self.user)
        review = owner.post(
            review_url(self.seller.pk, self.document.pk),
            {"status": "approved"},
            format="json",
        )
        delete = owner.delete(detail_url(self.seller.pk, self.document.pk))
        self.assertEqual(review.status_code, 403)
        self.assertEqual(delete.status_code, 403)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, PENDING)