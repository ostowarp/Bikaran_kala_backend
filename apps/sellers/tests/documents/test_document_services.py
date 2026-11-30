import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access.factories import make_user
from apps.catalog.exceptions import CatalogValidationError
from apps.core.models import AuditLog
from apps.stores.tests.base import PrivateMediaTestCase

from apps.sellers.documents import services as docs
from apps.sellers.documents.files import DOCUMENT_MAX_BYTES, clean_document_file
from apps.sellers.models import (
    SellerDocument,
    SellerDocumentStatus,
    SellerDocumentType,
    SellerType,
)
from apps.sellers.profile.services import register_seller

APPROVED = SellerDocumentStatus.APPROVED
REJECTED = SellerDocumentStatus.REJECTED
PENDING = SellerDocumentStatus.PENDING


def make_png(name="card.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def make_pdf(name="scan.pdf", extra=b""):
    return SimpleUploadedFile(
        name, b"%PDF-1.4\n" + extra, content_type="application/pdf"
    )


def make_seller():
    user = make_user()
    seller = register_seller(
        user=user,
        seller_type=SellerType.PERSONAL,
        name="فروشنده تست",
        phone_number=user.phone_number,
    )
    return user, seller


class DocumentFileTests(SimpleTestCase):
    def test_png_is_accepted_and_renamed(self):
        file = clean_document_file(make_png("my-card.png"))
        self.assertTrue(file.name.endswith(".png"))
        self.assertNotIn("my-card", file.name)

    def test_pdf_is_accepted_by_content(self):
        file = clean_document_file(make_pdf("scan.pdf"))
        self.assertTrue(file.name.endswith(".pdf"))
        self.assertEqual(file.read(5), b"%PDF-")

    def test_pdf_extension_comes_from_content_not_name(self):
        file = clean_document_file(make_pdf("scan.jpg"))
        self.assertTrue(file.name.endswith(".pdf"))

    def test_text_file_named_pdf_is_rejected(self):
        bad = SimpleUploadedFile("scan.pdf", b"hello world")
        with self.assertRaises(CatalogValidationError):
            clean_document_file(bad)

    def test_empty_file_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            clean_document_file(SimpleUploadedFile("a.pdf", b""))

    def test_none_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            clean_document_file(None)

    def test_pdf_over_limit_is_rejected(self):
        big = make_pdf("big.pdf", extra=b"0" * DOCUMENT_MAX_BYTES)
        with self.assertRaises(CatalogValidationError):
            clean_document_file(big)

    def test_broken_image_is_rejected(self):
        bad = SimpleUploadedFile("a.png", b"\x89PNG not really an image")
        with self.assertRaises(CatalogValidationError):
            clean_document_file(bad)


class DocumentServiceTests(PrivateMediaTestCase):
    def setUp(self):
        super().setUp()
        self.user, self.seller = make_seller()
        self.admin = make_user()

    def upload(self, seller=None, name="my-card.png"):
        return docs.upload_document(
            actor=self.user,
            seller=seller or self.seller,
            document_type=SellerDocumentType.NATIONAL_CARD,
            file=make_png(name),
        )

    def approve(self, document):
        return docs.review_document(
            actor=self.admin, document=document, status=APPROVED
        )

    def last_log(self, action):
        return AuditLog.objects.filter(action=action).order_by("id").last()

    # ---- آپلود ----

    def test_upload_saves_pending_document_and_file(self):
        doc = self.upload()
        self.assertEqual(doc.status, PENDING)
        self.assertEqual(doc.seller_id, self.seller.pk)
        self.assertTrue(self.private_path(doc.file).exists())
        self.assertNotIn("my-card", doc.file.name)

    def test_upload_logs_event_without_file_name(self):
        doc = self.upload()
        log = self.last_log(docs.UPLOADED)
        self.assertEqual(
            log.metadata,
            {"seller_id": self.seller.pk, "document_type": "national_card"},
        )
        self.assertEqual(log.target_id, str(doc.pk))
        self.assertEqual(log.actor, self.user)

    def test_unknown_document_type_is_rejected(self):
        with self.assertRaises(ValidationError):
            docs.upload_document(
                actor=self.user,
                seller=self.seller,
                document_type="passport",
                file=make_png(),
            )
        self.assertEqual(SellerDocument.objects.count(), 0)

    def test_bad_file_saves_nothing(self):
        with self.assertRaises(CatalogValidationError):
            docs.upload_document(
                actor=self.user,
                seller=self.seller,
                document_type=SellerDocumentType.OTHER,
                file=SimpleUploadedFile("a.png", b"bad"),
            )
        self.assertEqual(SellerDocument.objects.count(), 0)

    def test_limit_is_per_seller(self):
        with mock.patch.object(docs, "MAX_DOCUMENTS_PER_SELLER", 2):
            self.upload()
            self.upload()
            with self.assertRaises(ValidationError):
                self.upload()
            _, other = make_seller()
            doc = self.upload(seller=other)
        self.assertEqual(doc.seller_id, other.pk)
        self.assertEqual(SellerDocument.objects.filter(seller=self.seller).count(), 2)

    # ---- جایگزینی ----

    def test_replace_returns_approved_document_to_pending(self):
        doc = self.upload()
        self.approve(doc)
        old_path = self.private_path(doc.file)
        with self.captureOnCommitCallbacks(execute=True):
            doc = docs.replace_document(
                actor=self.user, document=doc, file=make_png("new.png")
            )
        self.assertEqual(doc.status, PENDING)
        self.assertIsNone(doc.reviewed_by)
        self.assertIsNone(doc.reviewed_at)
        self.assertFalse(old_path.exists())
        self.assertTrue(self.private_path(doc.file).exists())

    def test_replace_rejected_document_clears_reason(self):
        doc = self.upload()
        docs.review_document(
            actor=self.admin, document=doc, status=REJECTED, reason="blurry"
        )
        with self.captureOnCommitCallbacks(execute=True):
            doc = docs.replace_document(
                actor=self.user, document=doc, file=make_png("new.png")
            )
        self.assertEqual(doc.status, PENDING)
        self.assertEqual(doc.reject_reason, "")

    def test_replace_with_bad_file_keeps_old_file(self):
        doc = self.upload()
        path = self.private_path(doc.file)
        with self.assertRaises(CatalogValidationError):
            docs.replace_document(
                actor=self.user,
                document=doc,
                file=SimpleUploadedFile("x.png", b"bad"),
            )
        doc.refresh_from_db()
        self.assertEqual(self.private_path(doc.file), path)
        self.assertTrue(path.exists())

    def test_replace_logs_old_status(self):
        doc = self.upload()
        self.approve(doc)
        docs.replace_document(actor=self.user, document=doc, file=make_png("n.png"))
        log = self.last_log(docs.REPLACED)
        self.assertEqual(log.metadata["old_status"], "approved")

    # ---- حذف ----

    def test_seller_can_delete_pending_document(self):
        doc = self.upload()
        path = self.private_path(doc.file)
        with self.captureOnCommitCallbacks(execute=True):
            docs.delete_document(actor=self.user, document=doc)
        self.assertFalse(SellerDocument.objects.filter(pk=doc.pk).exists())
        self.assertFalse(path.exists())

    def test_seller_can_delete_rejected_document(self):
        doc = self.upload()
        docs.review_document(
            actor=self.admin, document=doc, status=REJECTED, reason="blurry"
        )
        with self.captureOnCommitCallbacks(execute=True):
            docs.delete_document(actor=self.user, document=doc)
        self.assertFalse(SellerDocument.objects.filter(pk=doc.pk).exists())

    def test_seller_cannot_delete_approved_document(self):
        doc = self.upload()
        self.approve(doc)
        with self.assertRaises(PermissionDenied):
            docs.delete_document(actor=self.user, document=doc)
        self.assertTrue(SellerDocument.objects.filter(pk=doc.pk).exists())
        self.assertTrue(self.private_path(doc.file).exists())

    def test_admin_can_delete_approved_document(self):
        doc = self.upload()
        self.approve(doc)
        with self.captureOnCommitCallbacks(execute=True):
            docs.delete_document(actor=self.admin, document=doc, by_admin=True)
        self.assertFalse(SellerDocument.objects.filter(pk=doc.pk).exists())
        log = self.last_log(docs.DELETED)
        self.assertTrue(log.metadata["by_admin"])
        self.assertEqual(log.metadata["status"], "approved")

    def test_file_is_removed_only_after_commit(self):
        doc = self.upload()
        path = self.private_path(doc.file)
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            docs.delete_document(actor=self.user, document=doc)
        self.assertTrue(path.exists())
        for callback in callbacks:
            callback()
        self.assertFalse(path.exists())

    # ---- بررسی ----

    def test_approve_sets_reviewer_and_time(self):
        doc = self.approve(self.upload())
        self.assertEqual(doc.status, APPROVED)
        self.assertEqual(doc.reviewed_by, self.admin)
        self.assertIsNotNone(doc.reviewed_at)

    def test_reject_requires_reason(self):
        doc = self.upload()
        for reason in ("", "   "):
            with self.subTest(reason=reason):
                with self.assertRaises(ValidationError):
                    docs.review_document(
                        actor=self.admin,
                        document=doc,
                        status=REJECTED,
                        reason=reason,
                    )
        doc.refresh_from_db()
        self.assertEqual(doc.status, PENDING)

    def test_reject_stores_reason_and_logs_it(self):
        doc = docs.review_document(
            actor=self.admin,
            document=self.upload(),
            status=REJECTED,
            reason="  blurry  ",
        )
        self.assertEqual(doc.status, REJECTED)
        self.assertEqual(doc.reject_reason, "blurry")
        log = self.last_log(docs.REVIEWED)
        self.assertEqual(log.metadata["new_status"], "rejected")
        self.assertEqual(log.metadata["reason"], "blurry")

    def test_pending_is_not_a_valid_review_status(self):
        with self.assertRaises(ValidationError):
            docs.review_document(
                actor=self.admin, document=self.upload(), status=PENDING
            )

    def test_review_can_be_repeated(self):
        doc = self.upload()
        docs.review_document(
            actor=self.admin, document=doc, status=REJECTED, reason="blurry"
        )
        doc = self.approve(doc)
        self.assertEqual(doc.status, APPROVED)
        self.assertEqual(doc.reject_reason, "")
        log = self.last_log(docs.REVIEWED)
        self.assertEqual(log.metadata["old_status"], "rejected")