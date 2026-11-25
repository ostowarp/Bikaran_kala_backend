from rest_framework import serializers

from apps.catalog.models import Attribute, AttributeOption

from .input_serializers import StrictSerializer
from .variant_input_serializers import _is_valid_id

OPTION_KINDS = (Attribute.ValueType.SELECT, Attribute.ValueType.COLOR)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class SpecsField(serializers.Field):
    """{"12": 6.7, "16": [50, 51]} را به {Attribute: مقدار} تبدیل می‌کند."""

    default_error_messages = {
        "not_a_dict": "مشخصات باید یک شیء از «شناسهٔ ویژگی» به «مقدار» باشند.",
        "bad_key": "شناسهٔ ویژگی باید عدد باشد.",
        "duplicate": "یک ویژگی نباید بیش از یک بار بیاید.",
        "unknown_attribute": "ویژگی انتخاب‌شده وجود ندارد.",
        "bad_option": "شناسهٔ گزینه باید عدد باشد.",
        "unknown_option": "گزینهٔ انتخاب‌شده وجود ندارد.",
        "not_a_list": "مقدار این ویژگی باید فهرستی از شناسهٔ گزینه‌ها باشد.",
        "bad_number": "مقدار عددی باید عدد باشد، نه متن یا بله/خیر.",
    }

    def _option_id(self, value):
        if not _is_int(value):
            self.fail("bad_option")
        if not _is_valid_id(value):
            self.fail("unknown_option")
        return value

    def _prepare(self, attribute, value):
        """شکل مقدار را بررسی می‌کند. گزینه‌ها هنوز شناسه‌اند."""
        if value is None:
            return None
        kind = attribute.value_type
        if kind in OPTION_KINDS:
            return self._option_id(value)
        if kind == Attribute.ValueType.MULTI_SELECT:
            if not isinstance(value, list):
                self.fail("not_a_list")
            return [self._option_id(item) for item in value]
        if kind == Attribute.ValueType.NUMBER:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                self.fail("bad_number")
        return value

    @staticmethod
    def _option_ids(prepared):
        ids = set()
        for attribute, value in prepared.items():
            if value is None:
                continue
            if attribute.value_type in OPTION_KINDS:
                ids.add(value)
            elif attribute.value_type == Attribute.ValueType.MULTI_SELECT:
                ids.update(value)
        return ids

    def _get_option(self, options, option_id):
        if option_id not in options:
            self.fail("unknown_option")
        return options[option_id]

    def _resolve(self, attribute, value, options):
        """شناسهٔ گزینه‌ها را به شیء تبدیل می‌کند."""
        if value is None:
            return None
        kind = attribute.value_type
        if kind in OPTION_KINDS:
            return self._get_option(options, value)
        if kind == Attribute.ValueType.MULTI_SELECT:
            return [self._get_option(options, item) for item in value]
        return value

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            self.fail("not_a_dict")
        raw = {}
        for key, value in data.items():
            try:
                attribute_id = int(key)
            except (TypeError, ValueError):
                self.fail("bad_key")
            if not _is_valid_id(attribute_id):
                self.fail("unknown_attribute")
            if attribute_id in raw:
                self.fail("duplicate")
            raw[attribute_id] = value
        attributes = Attribute.objects.in_bulk(list(raw))
        if len(attributes) != len(raw):
            self.fail("unknown_attribute")
        prepared = {
            attributes[attribute_id]: self._prepare(attributes[attribute_id], value)
            for attribute_id, value in raw.items()
        }
        options = AttributeOption.objects.in_bulk(list(self._option_ids(prepared)))
        return {
            attribute: self._resolve(attribute, value, options)
            for attribute, value in prepared.items()
        }

    def to_representation(self, value):
        return value


class SpecsSerializer(StrictSerializer):
    specs = SpecsField()