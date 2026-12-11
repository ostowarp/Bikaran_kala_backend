"""Pure rules of the parties (customers and suppliers).

Nothing here touches the database. Every function returns the cleaned
value or raises PartyRuleError with a Persian message that is safe to show.
"""

import datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator, validate_email
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.identifiers import normalize_email, normalize_phone_number
from apps.catalog.common.text import normalize_persian_text
from apps.sellers.validators import is_valid_national_code, normalize_digits
from apps.stores.profile.address_rules import (
    clean_place_name,
    clean_postal_code,
)

KIND_PERSON = "person"
KIND_COMPANY = "company"
KINDS = (KIND_PERSON, KIND_COMPANY)
_KIND_LABELS = {KIND_PERSON: "شخص", KIND_COMPANY: "شرکت"}

MAX_NAME_LENGTH = 150
MAX_NOTE_LENGTH = 1000
MAX_ADDRESS_LENGTH = 500
MAX_PLACE_LENGTH = 100
MAX_EMAIL_LENGTH = 254
MAX_WEBSITE_LENGTH = 200
MAX_REGISTRATION_LENGTH = 30
MAX_TAGS = 10
MAX_TAG_LENGTH = 32
PHONE_LENGTH = 11
NATIONAL_ID_LENGTH = 10
LEGAL_NATIONAL_ID_LENGTH = 11

COMMON_FIELDS = (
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
)
PERSON_ONLY_FIELDS = ("national_id", "birth_date")
COMPANY_ONLY_FIELDS = ("registration_number", "legal_national_id")

# What a cleared kind-specific field becomes in the database.
EMPTY_VALUES = {
    "national_id": "",
    "birth_date": None,
    "registration_number": "",
    "legal_national_id": "",
}

_URL_VALIDATOR = URLValidator(schemes=("http", "https"))


class PartyRuleError(ValueError):
    """A party rule is broken. The message is Persian and safe to show."""


class PartyFieldErrors(PartyRuleError):
    """Several fields are not valid. errors is {field: [messages]}."""

    def __init__(self, errors):
        super().__init__("Some party fields are not valid.")
        self.errors = errors


def _text(value, label):
    if not isinstance(value, str):
        raise PartyRuleError(f"{label} باید متن باشد.")
    return value


def _limit(text, limit, label):
    if len(text) > limit:
        raise PartyRuleError(
            f"{label} نباید بیشتر از {limit} نویسه باشد."
        )
    return text


def clean_kind(value):
    if value not in KINDS:
        raise PartyRuleError("نوع باید شخص یا شرکت باشد.")
    return value


def clean_roles(is_customer, is_supplier):
    if not isinstance(is_customer, bool) or not isinstance(is_supplier, bool):
        raise PartyRuleError("نقش‌ها باید درست یا نادرست باشند.")
    if not (is_customer or is_supplier):
        raise PartyRuleError(
            "حداقل یکی از نقش‌های مشتری یا تأمین‌کننده باید فعال باشد."
        )
    return is_customer, is_supplier


def clean_name(value):
    text = normalize_persian_text(_text(value, "نام"))
    if not text:
        raise PartyRuleError("نام را وارد کنید.")
    return _limit(text, MAX_NAME_LENGTH, "نام")


def clean_phone(value):
    text = _text(value, "شماره تماس").strip()
    if not text:
        return ""
    number = normalize_phone_number(text)
    if not (
        number.isascii()
        and number.isdigit()
        and number.startswith("0")
        and len(number) == PHONE_LENGTH
    ):
        raise PartyRuleError(
            "شماره تماس باید با 0 شروع شود و ۱۱ رقم باشد."
        )
    return number


def clean_note(value):
    text = _text(value, "یادداشت").strip()
    return _limit(text, MAX_NOTE_LENGTH, "یادداشت")


def clean_address(value):
    text = normalize_persian_text(_text(value, "آدرس"))
    return _limit(text, MAX_ADDRESS_LENGTH, "آدرس")


def clean_province(value):
    text = clean_place_name(_text(value, "استان"))
    return _limit(text, MAX_PLACE_LENGTH, "استان")


def clean_city(value):
    text = clean_place_name(_text(value, "شهر"))
    return _limit(text, MAX_PLACE_LENGTH, "شهر")


def clean_postal(value):
    try:
        return clean_postal_code(_text(value, "کد پستی"))
    except serializers.ValidationError as exc:
        raise PartyRuleError(str(exc.detail[0])) from exc


def clean_email(value):
    text = normalize_email(_text(value, "ایمیل"))
    if not text:
        return ""
    _limit(text, MAX_EMAIL_LENGTH, "ایمیل")
    try:
        validate_email(text)
    except DjangoValidationError as exc:
        raise PartyRuleError("ایمیل معتبر نیست.") from exc
    return text


def clean_website(value):
    text = _text(value, "وب‌سایت").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    _limit(text, MAX_WEBSITE_LENGTH, "وب‌سایت")
    try:
        _URL_VALIDATOR(text)
    except DjangoValidationError as exc:
        raise PartyRuleError("نشانی وب‌سایت معتبر نیست.") from exc
    return text


def clean_tags(value):
    if not isinstance(value, (list, tuple)):
        raise PartyRuleError("برچسب‌ها باید فهرست باشند.")
    if len(value) > MAX_TAGS:
        raise PartyRuleError(f"حداکثر {MAX_TAGS} برچسب مجاز است.")
    tags, seen = [], set()
    for item in value:
        tag = normalize_persian_text(_text(item, "برچسب"))
        if not tag:
            raise PartyRuleError("برچسب خالی مجاز نیست.")
        _limit(tag, MAX_TAG_LENGTH, "برچسب")
        key = tag.casefold()
        if key in seen:
            raise PartyRuleError("برچسب‌ها نباید تکراری باشند.")
        seen.add(key)
        tags.append(tag)
    return tags


def clean_national_id(value):
    text = normalize_digits(_text(value, "شماره ملی"))
    if not text:
        return ""
    if not is_valid_national_code(text):
        raise PartyRuleError("شماره ملی معتبر نیست.")
    return text


def clean_birth_date(value, today=None):
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime) or not isinstance(
        value, datetime.date
    ):
        raise PartyRuleError("تاریخ تولد معتبر نیست.")
    if value >= (today or timezone.localdate()):
        raise PartyRuleError("تاریخ تولد باید در گذشته باشد.")
    return value


def clean_registration_number(value):
    text = normalize_digits(_text(value, "شماره ثبت"))
    return _limit(text, MAX_REGISTRATION_LENGTH, "شماره ثبت")


def clean_legal_national_id(value):
    text = normalize_digits(_text(value, "شناسه ملی حقوقی"))
    if not text:
        return ""
    if not (
        len(text) == LEGAL_NATIONAL_ID_LENGTH
        and text.isascii()
        and text.isdigit()
    ):
        raise PartyRuleError("شناسه ملی حقوقی باید ۱۱ رقم باشد.")
    return text


CLEANERS = {
    "name": clean_name,
    "phone": clean_phone,
    "note": clean_note,
    "address": clean_address,
    "province": clean_province,
    "city": clean_city,
    "postal_code": clean_postal,
    "email": clean_email,
    "website": clean_website,
    "tags": clean_tags,
    "national_id": clean_national_id,
    "birth_date": clean_birth_date,
    "registration_number": clean_registration_number,
    "legal_national_id": clean_legal_national_id,
}


def specific_fields(kind):
    """The fields that belong only to this kind."""
    clean_kind(kind)
    if kind == KIND_PERSON:
        return PERSON_ONLY_FIELDS
    return COMPANY_ONLY_FIELDS


def fields_of_kind(kind):
    return COMMON_FIELDS + specific_fields(kind)


def fields_to_clear(old_kind, new_kind):
    """Changing the kind empties the fields of the old kind."""
    clean_kind(new_kind)
    if old_kind == new_kind:
        return ()
    return specific_fields(old_kind)


def clean_values(kind, values):
    """Clean the given fields for this kind and return {field: cleaned}.

    A field of the other kind is an error. All problems are collected and
    raised together as PartyFieldErrors.
    """
    allowed = fields_of_kind(kind)
    owner = _KIND_LABELS[
        KIND_COMPANY if kind == KIND_PERSON else KIND_PERSON
    ]
    cleaned, errors = {}, {}
    for field, value in values.items():
        if field not in CLEANERS:
            raise ValueError(f"Unknown party field: {field}")
        if field not in allowed:
            errors[field] = [f"این فیلد فقط برای {owner} است."]
            continue
        try:
            cleaned[field] = CLEANERS[field](value)
        except PartyRuleError as exc:
            errors[field] = [str(exc)]
    if errors:
        raise PartyFieldErrors(errors)
    return cleaned