"""ثبت، جایگزینی، حذف و بررسی مدارک فروشنده.

فایل قدیمی یا حذف‌شده فقط بعد از موفقیت تراکنش (on_commit) از دیسک پاک می‌شود.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError


from apps.core.audit import log_event
from apps.sellers.models import (
    Seller,
    SellerDocument,
    SellerDocumentStatus,
    SellerDocumentType,
)
from .files import clean_document_file

MAX_DOCUMENTS_PER_SELLER = 10
REVIEW_STATUSES = (SellerDocumentStatus.APPROVED, SellerDocumentStatus.REJECTED)

UPLOADED = "seller.document_uploaded"
REPLACED = "seller.document_replaced"
DELETED = "seller.document_deleted"
REVIEWED = "seller.document_reviewed"


def _meta(document, **extra):
    """فقط شناسه و نوع و وضعیت؛ هرگز نام فایل."""
    return {
        "seller_id": document.seller_id,
        "document_type": document.document_type,
        **extra,
    }


def _locked(document):
    return SellerDocument.objects.select_for_update().get(pk=document.pk)


def _delete_file_after_commit(storage, name):
    if name:
        transaction.on_commit(lambda: storage.delete(name))


def upload_document(*, actor, seller, document_type, file):
    """مدرک تازه می‌گذارد (حداکثر ۱۰ مدرک برای هر فروشنده)."""
    if document_type not in SellerDocumentType.values:
        raise ValidationError({"document_type": ["نوع مدرک معتبر نیست."]})

    cleaned = clean_document_file(file)

    with transaction.atomic():
        # قفل فروشنده تا دو آپلود هم‌زمان از سقف رد نشوند
        Seller.objects.select_for_update().get(pk=seller.pk)
        count = SellerDocument.objects.filter(seller_id=seller.pk).count()
        if count >= MAX_DOCUMENTS_PER_SELLER:
            raise ValidationError(
                {
                    "file": [
                        f"هر فروشنده حداکثر {MAX_DOCUMENTS_PER_SELLER} مدرک می‌تواند داشته باشد."
                    ]
                }
            )
        document = SellerDocument(seller=seller, document_type=document_type)
        document.file.save(cleaned.name, cleaned, save=False)
        document.save()
        log_event(
            action=UPLOADED, actor=actor, target=document, metadata=_meta(document)
        )
    return document


def replace_document(*, actor, document, file):
    """فایل مدرک را عوض می‌کند و وضعیت را به «در انتظار» برمی‌گرداند."""
    cleaned = clean_document_file(file)

    with transaction.atomic():
        document = _locked(document)
        old_status = document.status
        old_name = document.file.name
        storage = document.file.storage

        document.file.save(cleaned.name, cleaned, save=False)
        document.status = SellerDocumentStatus.PENDING
        document.reject_reason = ""
        document.reviewed_by = None
        document.reviewed_at = None
        document.save()

        _delete_file_after_commit(storage, old_name)
        log_event(
            action=REPLACED,
            actor=actor,
            target=document,
            metadata=_meta(document, old_status=old_status),
        )
    return document


def delete_document(*, actor, document, by_admin=False):
    """مدرک را حذف می‌کند. فروشنده مدرک تأییدشده را نمی‌تواند حذف کند."""
    with transaction.atomic():
        document = _locked(document)
        if not by_admin and document.status == SellerDocumentStatus.APPROVED:
            raise PermissionDenied(
                "مدرک تأییدشده را نمی‌توان حذف کرد. فقط می‌توانید فایل آن را جایگزین کنید."
            )
        # لاگ قبل از حذف، چون بعد از حذف شناسه از بین می‌رود
        log_event(
            action=DELETED,
            actor=actor,
            target=document,
            metadata=_meta(document, status=document.status, by_admin=by_admin),
        )
        storage = document.file.storage
        name = document.file.name
        document.delete()
        _delete_file_after_commit(storage, name)


def review_document(*, actor, document, status, reason=""):
    """مدرک را تأیید یا رد می‌کند. رد بدون دلیل ممکن نیست؛ بررسی دوباره آزاد است."""
    if status not in REVIEW_STATUSES:
        raise ValidationError({"status": ["وضعیت باید approved یا rejected باشد."]})
    reason = (reason or "").strip()
    rejected = status == SellerDocumentStatus.REJECTED
    if rejected and not reason:
        raise ValidationError({"reason": ["وارد کردن دلیل رد الزامی است."]})

    with transaction.atomic():
        document = _locked(document)
        old_status = document.status
        document.status = status
        document.reject_reason = reason if rejected else ""
        document.reviewed_by = actor
        document.reviewed_at = timezone.now()
        document.save()

        metadata = _meta(document, old_status=old_status, new_status=status)
        if rejected:
            metadata["reason"] = reason
        log_event(action=REVIEWED, actor=actor, target=document, metadata=metadata)
    return document