from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.inventory.models import WarehouseLocation

from . import rules


class LocationSerializer(serializers.ModelSerializer):
    """Read-only output of a warehouse location."""

    class Meta:
        model = WarehouseLocation
        fields = [
            "id",
            "code",
            "name",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


def _text(label, **kwargs):
    # Blank is allowed here on purpose: the service checks the rules
    # and gives the Persian message.
    return serializers.CharField(
        allow_blank=True,
        error_messages={
            "required": f"{label} الزامی است.",
            "null": f"{label} الزامی است.",
            "invalid": f"{label} معتبر نیست.",
        },
        **kwargs,
    )


class LocationCreateSerializer(StrictSerializer):
    code = _text("کد محل")
    name = _text("نام محل", required=False, default="")


class LocationUpdateSerializer(StrictSerializer):
    name = _text("نام محل")


class LocationQuerySerializer(serializers.Serializer):
    """Filters of the location list. Unknown keys (page, ...) are ignored."""

    prefix = serializers.CharField(
        required=False,
        allow_blank=True,
        error_messages={
            "invalid": "پیشوند کد معتبر نیست.",
        },
    )
    is_active = serializers.ChoiceField(
        choices=["true", "false"],
        required=False,
        error_messages={
            "invalid_choice": "مقدار فعال بودن باید true یا false باشد."
        },
    )

    def validate_prefix(self, value):
        if not value:
            raise serializers.ValidationError(
                "پیشوند کد نمی‌تواند خالی باشد."
            )
        try:
            return rules.clean_prefix(value)
        except rules.LocationRuleError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        if "is_active" in attrs:
            attrs["is_active"] = attrs["is_active"] == "true"
        return attrs