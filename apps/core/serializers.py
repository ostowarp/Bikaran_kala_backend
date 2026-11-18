from rest_framework import serializers


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.CharField()


class ErrorBodySerializer(serializers.Serializer):
    """فقط برای نمایش شکل خطا در مستندات Swagger."""

    code = serializers.CharField()
    message = serializers.CharField()
    details = serializers.DictField()


class ErrorResponseSerializer(serializers.Serializer):
    error = ErrorBodySerializer()