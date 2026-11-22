"""
Serializerهای access: فقط شکل ورودی و خروجی.
قانون‌های اصلی (بالا کشیدن دسترسی، نام تکراری و...) در سرویس‌ها هستند.
"""
from rest_framework import serializers

from .registry.types import PLATFORM, STORE




# ---------- مجوزهای من ----------

class MyPermissionsSerializer(serializers.Serializer):
    permissions = serializers.ListField(child=serializers.CharField())


# ---------- فهرست مجوزها ----------

class CatalogQuerySerializer(serializers.Serializer):
    scope = serializers.ChoiceField(choices=[STORE, PLATFORM], default=STORE)


class CatalogPermissionSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    sensitive = serializers.BooleanField()


class CatalogModuleSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    permissions = CatalogPermissionSerializer(many=True)