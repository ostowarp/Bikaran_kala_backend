from rest_framework import serializers

from apps.catalog.models import Attribute, AttributeOption

from .input_serializers import StrictSerializer
from .variant_services import DIMENSION_FIELDS

VARIANT_NAME_MAX = 255
MAX_ID = 2**31 - 1


def _is_valid_id(number):
    return 1 <= number <= MAX_ID

def _dimension_field(name, **extra):
    maximum = DIMENSION_FIELDS[name][1]
    return serializers.IntegerField(
        min_value=1, max_value=maximum, required=False, allow_null=True, **extra
    )

class OptionsField(serializers.Field):
    """{"3": 20, "4": 31} را به {Attribute: AttributeOption} تبدیل می‌کند."""

    default_error_messages = {
        "not_a_dict": "مقدارهای تنوع باید یک شیء از «شناسهٔ ویژگی» به «شناسهٔ گزینه» باشند.",
        "bad_key": "شناسهٔ ویژگی باید عدد باشد.",
        "bad_value": "شناسهٔ گزینه باید عدد باشد.",
        "duplicate": "یک ویژگی نباید بیش از یک بار بیاید.",
        "unknown_attribute": "ویژگی انتخاب‌شده وجود ندارد.",
        "unknown_option": "گزینهٔ انتخاب‌شده وجود ندارد.",
    }

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            self.fail("not_a_dict")
        pairs = {}
        for key, value in data.items():
            try:
                attribute_id = int(key)
            except (TypeError, ValueError):
                self.fail("bad_key")
            if isinstance(value, bool) or not isinstance(value, int):
                self.fail("bad_value")
            if not _is_valid_id(attribute_id):
                self.fail("unknown_attribute")
            if not _is_valid_id(value):
                self.fail("unknown_option")
            if attribute_id in pairs:
                self.fail("duplicate")
            pairs[attribute_id] = value
        attributes = Attribute.objects.in_bulk(list(pairs))
        options = AttributeOption.objects.in_bulk(list(set(pairs.values())))
        result = {}
        for attribute_id, option_id in pairs.items():
            if attribute_id not in attributes:
                self.fail("unknown_attribute")
            if option_id not in options:
                self.fail("unknown_option")
            result[attributes[attribute_id]] = options[option_id]
        return result

    def to_representation(self, value):
        return value


class VariantCreateSerializer(StrictSerializer):
    name = serializers.CharField(
        max_length=VARIANT_NAME_MAX, required=False, allow_blank=True, default=""
    )
    options = OptionsField(required=False, default=dict)
    weight_grams = _dimension_field("weight_grams", default=None)
    length_mm = _dimension_field("length_mm", default=None)
    width_mm = _dimension_field("width_mm", default=None)
    height_mm = _dimension_field("height_mm", default=None)

    def validate(self, attrs):
        if not attrs["name"] and not attrs["options"]:
            raise serializers.ValidationError(
                "برای واریانت جدید، نام یا حداقل یک گزینه لازم است."
            )
        return attrs


class VariantUpdateSerializer(StrictSerializer):
    name = serializers.CharField(
        max_length=VARIANT_NAME_MAX, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)
    weight_grams = _dimension_field("weight_grams")
    length_mm = _dimension_field("length_mm")
    width_mm = _dimension_field("width_mm")
    height_mm = _dimension_field("height_mm")


class VariantOptionsSerializer(StrictSerializer):
    options = OptionsField()