from rest_framework import serializers

from .input_serializers import StrictSerializer


class ImageUploadSerializer(StrictSerializer):
    image = serializers.FileField(
        allow_empty_file=True,
        error_messages={
            "required": "فایل تصویر لازم است.",
            "invalid": "فایل ارسالی معتبر نیست.",
        },
    )
    variant_id = serializers.IntegerField(
        required=False, allow_null=True, default=None, min_value=1
    )