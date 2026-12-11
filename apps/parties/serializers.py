from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from . import rules
from .models import Party


OUTPUT_FIELDS = (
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
)


def _text(label, **kwargs):
    return serializers.CharField(
        allow_blank=True,
        error_messages={
            "required": f"{label} الزامی است.",
            "null": f"{label} الزامی است.",
            "invalid": f"{label} معتبر نیست.",
        },
        **kwargs,
    )


class StrictBooleanField(serializers.Field):
    default_error_messages = {
        "invalid": "مقدار باید درست یا نادرست باشد.",
        "null": "این مقدار نباید تهی باشد.",
    }

    def to_internal_value(self, value):
        if type(value) is not bool:
            self.fail("invalid")
        return value

    def to_representation(self, value):
        return bool(value)


class PartyBirthDateField(serializers.DateField):
    def __init__(self, **kwargs):
        kwargs.setdefault("input_formats", ["%Y-%m-%d"])
        kwargs.setdefault(
            "error_messages",
            {"invalid": "تاریخ تولد معتبر نیست."},
        )
        super().__init__(**kwargs)

    def to_internal_value(self, value):
        if value == "":
            return None
        return super().to_internal_value(value)


class PartySerializer(serializers.ModelSerializer):
    class Meta:
        model = Party
        fields = OUTPUT_FIELDS
        read_only_fields = OUTPUT_FIELDS


class PartyInputSerializer(StrictSerializer):
    kind = _text("نوع", required=False)
    name = _text("نام", required=False)
    phone = _text("شماره تماس", required=False)
    note = _text("یادداشت", required=False)
    address = _text("آدرس", required=False)
    province = _text("استان", required=False)
    city = _text("شهر", required=False)
    postal_code = _text("کد پستی", required=False)
    email = _text("ایمیل", required=False)
    website = _text("وب‌سایت", required=False)
    tags = serializers.JSONField(required=False, allow_null=True)
    national_id = _text("شماره ملی", required=False)
    birth_date = PartyBirthDateField(
        required=False,
        allow_null=True,
    )
    registration_number = _text("شماره ثبت", required=False)
    legal_national_id = _text("شناسه ملی حقوقی", required=False)
    is_customer = StrictBooleanField(required=False)
    is_supplier = StrictBooleanField(required=False)


class PartyCreateSerializer(PartyInputSerializer):
    pass


class PartyUpdateSerializer(PartyInputSerializer):
    pass


class PartyQuerySerializer(StrictSerializer):
    page = serializers.CharField(required=False, allow_blank=True)
    page_size = serializers.CharField(required=False, allow_blank=True)
    search = serializers.CharField(required=False, allow_blank=True)
    kind = serializers.ChoiceField(
        choices=rules.KINDS,
        required=False,
        error_messages={
            "invalid_choice": "نوع باید شخص یا شرکت باشد.",
        },
    )
    is_active = serializers.ChoiceField(
        choices=("true", "false"),
        required=False,
        error_messages={
            "invalid_choice": "مقدار باید true یا false باشد.",
        },
    )
    tag = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if "tag" in attrs:
            try:
                attrs["tag"] = rules.clean_tags([attrs["tag"]])[0]
            except rules.PartyRuleError as exc:
                raise serializers.ValidationError(
                    {"tag": [str(exc)]}
                ) from exc
        if "is_active" in attrs:
            attrs["is_active"] = attrs["is_active"] == "true"
        return attrs