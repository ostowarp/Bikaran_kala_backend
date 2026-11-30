from django.core.files.uploadedfile import SimpleUploadedFile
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
from apps.stores.tests.base import PrivateMediaTestCase

APPROVED = SellerDocumentStatus.APPROVED
REJECTED = SellerDocumentStatus.REJECTED
PENDING = SellerDocumentStatus.PENDING

LIST_URL = "/api/v1/sellers/me/documents/"


def detail_url(document):
    return f"{LIST_URL}{document.pk}/"


def file_url(document):
    return f"{LIST_URL}{document.pk}/file/"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


class SellerDocumentApiTests(PrivateMediaTestCase):
    def setUp(self):
        super().setUp()
        self.user, self.seller = make_seller()
        self.client = client_for(self.user)
        self.reviewer = make_user()

    def make_document(self, seller=None, status=PENDING, file=None):
        seller = seller or self.seller
        document = docs.upload_document(
            actor=seller.owner,
            seller=seller,
            document_type=SellerDocumentType.NATIONAL_CARD,
            file=file or make_png(),
        )
        if status == APPROVED:
            document = docs.review_document(
                actor=self.reviewer, document=document, status=APPROVED
            )
        elif status == REJECTED:
            document = docs.review_document(
                actor=self.reviewer,
                document=document,
                status=REJECTED,
                reason="تصویر خوانا نیست.",
            )
        return document

    def upload(self, **overrides):
        data = {"document_type": "national_card", "file": make_png()}
        data.update(overrides)
        return self.client.post(LIST_URL, data, format="multipart")

    # فهرست

    def test_list_is_empty_at_first(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.data), [])

    def test_list_shows_only_my_documents(self):
        mine = self.make_document()
        _, other = make_seller()
        self.make_document(seller=other)
        response = self.client.get(LIST_URL)
        self.assertEqual([item["id"] for item in response.data], [mine.pk])

    def test_document_fields_are_exact(self):
        self.make_document(status=REJECTED)
        response = self.client.get(LIST_URL)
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
            },
        )
        self.assertEqual(response.data[0]["reject_reason"], "تصویر خوانا نیست.")

    # آپلود

    def test_upload_png(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["document_type"], "national_card")
        self.assertNotIn("file", response.data)
        self.assertEqual(SellerDocument.objects.filter(seller=self.seller).count(), 1)

    def test_upload_pdf(self):
        response = self.upload(document_type="business_license", file=make_pdf())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["document_type"], "business_license")

    def test_upload_bad_file_is_rejected(self):
        bad = SimpleUploadedFile("card.png", b"not an image")
        response = self.upload(file=bad)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SellerDocument.objects.count(), 0)

    def test_upload_bad_type_is_rejected(self):
        response = self.upload(document_type="passport")
        self.assertEqual(response.status_code, 400)

    def test_upload_without_file_is_rejected(self):
        response = self.client.post(
            LIST_URL, {"document_type": "national_card"}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)

    def test_upload_unknown_field_is_rejected(self):
        response = self.upload(status="approved")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SellerDocument.objects.count(), 0)

    def test_eleventh_document_is_rejected(self):
        for _ in range(10):
            self.make_document()
        response = self.upload()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SellerDocument.objects.filter(seller=self.seller).count(), 10)

    # دسترسی

    def test_anonymous_cannot_list(self):
        response = client_for().get(LIST_URL)
        self.assertIn(response.status_code, (401, 403))

    def test_user_without_seller_gets_404(self):
        response = client_for(make_user()).get(LIST_URL)
        self.assertEqual(response.status_code, 404)

    # حذف

    def test_delete_pending_document(self):
        document = self.make_document()
        response = self.client.delete(detail_url(document))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SellerDocument.objects.filter(pk=document.pk).exists())

    def test_delete_rejected_document(self):
        document = self.make_document(status=REJECTED)
        response = self.client.delete(detail_url(document))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SellerDocument.objects.filter(pk=document.pk).exists())

    def test_delete_approved_document_is_forbidden(self):
        document = self.make_document(status=APPROVED)
        response = self.client.delete(detail_url(document))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(SellerDocument.objects.filter(pk=document.pk).exists())

    def test_cannot_delete_other_sellers_document(self):
        _, other = make_seller()
        document = self.make_document(seller=other)
        response = self.client.delete(detail_url(document))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SellerDocument.objects.filter(pk=document.pk).exists())

    # جایگزینی

    def test_replace_approved_document_goes_back_to_pending(self):
        document = self.make_document(status=APPROVED)
        response = self.client.put(
            detail_url(document), {"file": make_png("new.png")}, format="multipart"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")
        self.assertIsNone(response.data["reviewed_at"])
        self.assertEqual(response.data["reject_reason"], "")
        document.refresh_from_db()
        self.assertIsNone(document.reviewed_by)

    def test_cannot_replace_other_sellers_document(self):
        _, other = make_seller()
        document = self.make_document(seller=other, status=APPROVED)
        response = self.client.put(
            detail_url(document), {"file": make_png()}, format="multipart"
        )
        self.assertEqual(response.status_code, 404)
        document.refresh_from_db()
        self.assertEqual(document.status, APPROVED)

    # دانلود

    def test_download_own_file(self):
        document = self.make_document(file=make_pdf(extra=b"secret"))
        response = self.client.get(file_url(document))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Content-Type"], "application/pdf")
        content = b"".join(response.streaming_content)
        self.assertIn(b"secret", content)

    def test_cannot_download_other_sellers_file(self):
        _, other = make_seller()
        document = self.make_document(seller=other)
        response = self.client.get(file_url(document))
        self.assertEqual(response.status_code, 404)