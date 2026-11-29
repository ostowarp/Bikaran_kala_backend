from rest_framework import serializers

from apps.stores.models import Store


class PublicStoreSerializer(serializers.ModelSerializer):
    """فهرست مجاز صریح: فقط همین پنج فیلد عمومی‌اند؛ فیلد جدید مدل خودکار عمومی نمی‌شود."""

    logo = serializers.SerializerMethodField()
    business_category = serializers.SerializerMethodField()

    def get_logo(self, obj):
        """آدرس لوگو یا None اگر لوگو ندارد."""
        return obj.logo.url if obj.logo else None

    def get_business_category(self, obj):
        """نوع کسب‌وکار به شکل {id, name} یا None."""
        category = obj.business_category
        if category is None:
            return None
        return {"id": category.id, "name": category.name}

    class Meta:
        model = Store
        fields = ["name", "slug", "logo", "description", "business_category"]
        read_only_fields = fields
