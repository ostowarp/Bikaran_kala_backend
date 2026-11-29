from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer


class StoreStampUploadSerializer(StrictSerializer):
    stamp = serializers.FileField(
        error_messages={"required": "فایل مهر را انتخاب کنید."}
    )


class StoreStampSerializer(serializers.Serializer):
    has_stamp = serializers.BooleanField()
