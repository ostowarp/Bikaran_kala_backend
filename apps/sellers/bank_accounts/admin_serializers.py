from rest_framework import serializers

from apps.sellers.models import SellerBankAccount


class AdminSellerBankAccountSerializer(serializers.ModelSerializer):
    """خروجی برای مدیر پلتفرم؛ شبای کامل."""

    class Meta:
        model = SellerBankAccount
        fields = [
            "id",
            "holder_name",
            "sheba",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields