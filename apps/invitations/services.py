"""سرویس‌های دعوت‌نامه (منطق کسب‌وکار).

نکته: چک «آیا این کاربر اجازهٔ دعوت‌کردن دارد؟» کار لایهٔ API است
(permission members.member.invite). اینجا فقط قوانین خود دعوت‌نامه است.
"""

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.access.checks import is_store_owner
from apps.access.exceptions import (
    InvalidRoleError,
    MemberAlreadyExistsError,
    OwnerCannotBeMemberError,
)
from apps.access.members.services import add_store_member
from apps.access.models import Scope, StoreMembership
from apps.access.roles.services import assert_can_grant
from apps.core.audit import log_event
from apps.accounts.identifiers import (
    normalize_phone_number,
    phone_number_validator,
)

from .exceptions import (
    AccountAlreadyExistsError,
    InvalidNameError,
    InvalidPasswordError,
    InvalidPhoneError,
    InvitationExpiredError,
    InvitationNotFoundError,
    InvitationNotPendingError,
    InvitationPhoneMismatchError,
)
from .models import Invitation, InvitationStatus

from django.contrib.auth.password_validation import validate_password

User = get_user_model()

# دعوت‌نامه چند روز اعتبار دارد
INVITATION_VALID_DAYS = 7


def generate_token():
    """یک کد مخفی تصادفی و غیرقابل‌حدس می‌سازد (این همان بخش لینک است)."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token):
    """اثر انگشت (SHA-256) کد را برمی‌گرداند: رشته‌ای ۶۴ کاراکتری."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_expired(invitation, now=None):
    """منقضی‌شدن ذخیره نمی‌شود؛ pending بودن + گذشتن از expires_at یعنی منقضی."""
    now = now or timezone.now()
    return invitation.expires_at <= now


def clean_phone(raw):
    """
    شمارهٔ ورودی را تمیز و بررسی می‌کند.
    خروجی: شمارهٔ استاندارد 09xxxxxxxxx
    اگر معتبر نباشد: InvalidPhoneError
    """
    if not isinstance(raw, str):
        raise InvalidPhoneError()
    value = normalize_phone_number(raw)
    try:
        phone_number_validator(value)
    except ValidationError:
        raise InvalidPhoneError()
    return value

def _masked_phone(phone):
    """برای لاگ: 0912***4567"""
    return f"{phone[:4]}***{phone[-4:]}"


def _check_role_for_store(role, store):
    """نقش باید از نوع فروشگاه باشد: آماده یا متعلق به همین فروشگاه."""
    if role.scope != Scope.STORE or role.store_id not in (None, store.pk):
        raise InvalidRoleError()


def _role_codes(role):
    return set(role.permissions.values_list("code", flat=True))


def _lock_usable_invitation(raw_token, now):
    """دعوت‌نامه را با توکن پیدا و قفل می‌کند و مطمئن می‌شود هنوز قابل استفاده است."""
    if not isinstance(raw_token, str) or not raw_token:
        raise InvitationNotFoundError()
    invitation = (
        Invitation.objects.select_for_update()
        .filter(token_hash=hash_token(raw_token))
        .first()
    )
    if invitation is None:
        raise InvitationNotFoundError()
    if invitation.status != InvitationStatus.PENDING:
        raise InvitationNotPendingError()
    if is_expired(invitation, now=now):
        raise InvitationExpiredError()
    return invitation


@transaction.atomic
def create_invitation(*, store, role, phone_number, invited_by=None):
    """
    دعوت‌نامهٔ تازه برای یک شماره در یک فروشگاه می‌سازد.

    خروجی: (invitation, raw_token)
    raw_token فقط همین یک بار برگردانده می‌شود و در دیتابیس ذخیره نمی‌شود.
    اگر برای همین شماره در همین فروشگاه دعوت در انتظار قبلی باشد، لغو می‌شود.
    """
    phone = clean_phone(phone_number)
    _check_role_for_store(role, store)
    assert_can_grant(actor=invited_by, store=store, codes=_role_codes(role))

    # اگر کاربری با این شماره از قبل وجود دارد، صاحب یا عضو فعال نباشد
    existing_user = User.objects.filter(phone_number=phone).first()
    if existing_user is not None:
        if is_store_owner(existing_user, store):
            raise OwnerCannotBeMemberError()
        already_active = StoreMembership.objects.filter(
            store=store, user=existing_user, is_active=True
        ).exists()
        if already_active:
            raise MemberAlreadyExistsError()

    # اگر دعوت در انتظار قبلی برای همین فروشگاه و شماره هست، لغوش کن
    Invitation.objects.select_for_update().filter(
        store=store,
        phone_number=phone,
        status=InvitationStatus.PENDING,
    ).update(status=InvitationStatus.CANCELLED)

    raw_token = generate_token()
    now = timezone.now()
    invitation = Invitation.objects.create(
        store=store,
        role=role,
        phone_number=phone,
        token_hash=hash_token(raw_token),
        status=InvitationStatus.PENDING,
        expires_at=now + timedelta(days=INVITATION_VALID_DAYS),
        invited_by=invited_by,
    )
    log_event(
        action="invitation.created",
        actor=invited_by,
        store=store,
        target=invitation,
        metadata={"role": role.name, "phone": _masked_phone(phone)},
    )
    return invitation, raw_token

@transaction.atomic
def cancel_invitation(*, invitation, actor=None):
    """
    دعوت‌نامهٔ در انتظار را باطل می‌کند.
    دعوت‌نامهٔ منقضی‌شدهٔ هنوز-pending را هم می‌شود لغو کرد
    (تا جای دعوت تازه برای همان شماره آزاد شود).
    """
    locked = Invitation.objects.select_for_update().get(pk=invitation.pk)
    if locked.status != InvitationStatus.PENDING:
        raise InvitationNotPendingError()
    locked.status = InvitationStatus.CANCELLED
    locked.save(update_fields=["status"])
    log_event(
        action="invitation.cancelled",
        actor=actor,
        store=locked.store,
        target=locked,
        metadata={"phone": _masked_phone(locked.phone_number)},
    )
    return locked

@transaction.atomic
def renew_invitation(*, invitation, actor=None):
    """
    تمدید دعوت‌نامهٔ در انتظار (حتی اگر تاریخش گذشته باشد).
    دعوت قبلی لغو می‌شود و دعوت تازه با لینک جدید و ۷ روز اعتبار ساخته می‌شود.

    خروجی: (new_invitation, raw_token)
    """
    locked = Invitation.objects.select_for_update().get(pk=invitation.pk)
    if locked.status != InvitationStatus.PENDING:
        raise InvitationNotPendingError()

    new_invitation, raw_token = create_invitation(
        store=locked.store,
        role=locked.role,
        phone_number=locked.phone_number,
        invited_by=actor,
    )
    log_event(
        action="invitation.renewed",
        actor=actor,
        store=locked.store,
        target=new_invitation,
        metadata={"previous_invitation_id": locked.pk},
    )
    return new_invitation, raw_token


@transaction.atomic
def accept_invitation_as_user(*, raw_token, user):
    """
    قبول دعوت‌نامه توسط کاربری که از قبل حساب دارد و وارد شده است.

    خروجی: (invitation, membership)
    """
    now = timezone.now()
    invitation = _lock_usable_invitation(raw_token, now)

    if not user.phone_number or user.phone_number != invitation.phone_number:
        raise InvitationPhoneMismatchError()

    membership = add_store_member(
        store=invitation.store,
        user=user,
        role=invitation.role,
        invited_by=invitation.invited_by,
    )

    invitation.status = InvitationStatus.ACCEPTED
    invitation.accepted_by = user
    invitation.accepted_at = now
    invitation.save(update_fields=["status", "accepted_by", "accepted_at"])
    log_event(
        action="invitation.accepted",
        actor=user,
        store=invitation.store,
        target=invitation,
        metadata={
            "role": invitation.role.name,
            "invited_by_id": invitation.invited_by_id,
        },
    )
    return invitation, membership

def _clean_person_name(value, field_name):
    """نام یا نام خانوادگی: متن غیرخالی و در حد طول فیلد مدل."""
    value = value.strip() if isinstance(value, str) else ""
    max_length = User._meta.get_field(field_name).max_length
    if not value or len(value) > max_length:
        raise InvalidNameError()
    return value


@transaction.atomic
def accept_invitation_as_new_user(
    *, raw_token, first_name, last_name, password
):
    """
    قبول دعوت توسط کسی که هنوز حساب ندارد: حساب می‌سازد و عضو می‌کند.
    شمارهٔ حساب همان شمارهٔ روی دعوت‌نامه است (از ورودی گرفته نمی‌شود).

    خروجی: (invitation, membership, user)
    """
    now = timezone.now()
    invitation = _lock_usable_invitation(raw_token, now)

    if User.objects.filter(phone_number=invitation.phone_number).exists():
        raise AccountAlreadyExistsError()

    first = _clean_person_name(first_name, "first_name")
    last = _clean_person_name(last_name, "last_name")

    if not isinstance(password, str):
        raise InvalidPasswordError()
    try:
        validate_password(password)
    except ValidationError as exc:
        raise InvalidPasswordError(" ".join(exc.messages))

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                phone_number=invitation.phone_number,
                password=password,
                first_name=first,
                last_name=last,
            )
    except IntegrityError:
        raise AccountAlreadyExistsError()

    # قانون قبول (قفل شماره، عضویت، نگهبان ارتقا) فقط در همین تابع است
    invitation, membership = accept_invitation_as_user(
        raw_token=raw_token, user=user
    )
    return invitation, membership, user


def preview_invitation(*, raw_token):
    """
    فقط می‌خواند: دعوت را پیدا می‌کند و بررسی می‌کند هنوز قابل قبول است.
    چیزی را قفل یا مصرف نمی‌کند.

    خروجی: (invitation, has_account)
    """
    if not isinstance(raw_token, str) or not raw_token:
        raise InvitationNotFoundError()
    invitation = (
        Invitation.objects.select_related("store", "role")
        .filter(token_hash=hash_token(raw_token))
        .first()
    )
    if invitation is None:
        raise InvitationNotFoundError()
    if invitation.status != InvitationStatus.PENDING:
        raise InvitationNotPendingError()
    if is_expired(invitation):
        raise InvitationExpiredError()
    has_account = User.objects.filter(phone_number=invitation.phone_number).exists()
    return invitation, has_account