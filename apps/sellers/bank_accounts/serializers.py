from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.sellers.models import SellerBankAccount


def mask_sheba(sheba):
    """چهار حرف اول و چهار حرف آخر را نگه می‌دارد، وسط را پنهان می‌کند."""
    if len(sheba) < 9:
        return "*" * len(sheba)
    return f"{sheba[:4]}\u2026{sheba[-4:]}"


class SellerBankAccountSerializer(serializers.ModelSerializer):
    """خروجی برای خود فروشنده؛ شبا همیشه ماسک‌شده است."""

    sheba = serializers.SerializerMethodField()

    class Meta:
        model = SellerBankAccount
        fields = ["id", "holder_name", "sheba", "is_default", "created_at"]
        read_only_fields = fields

    def get_sheba(self, obj) -> str:
        return mask_sheba(obj.sheba)


class SellerBankAccountCreateSerializer(StrictSerializer):
    holder_name = serializers.CharField(
        max_length=150,
        error_messages={
            "required": "نام صاحب حساب الزامی است.",
            "blank": "نام صاحب حساب الزامی است.",
            "null": "نام صاحب حساب الزامی است.",
            "max_length": "نام صاحب حساب حداکثر ۱۵۰ حرف می‌تواند باشد.",
        },
    )
    sheba = serializers.CharField(
        max_length=40,
        error_messages={
            "required": "شماره شبا الزامی است.",
            "blank": "شماره شبا الزامی است.",
            "null": "شماره شبا الزامی است.",
            "max_length": "شماره شبا معتبر نیست. نمونه: IR062960000000100324200001",
        },
    )