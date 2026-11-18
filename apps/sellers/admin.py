from django.contrib import admin

from .models import Seller


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "seller_type", "status", "created_at")
    list_filter = ("status", "seller_type")
    search_fields = ("name", "phone_number", "owner__phone_number", "owner__email")
    raw_id_fields = ("owner",)
    # وضعیت فقط از راه سرویس عوض می‌شود تا ماشین وضعیت دور زده نشود
    readonly_fields = ("status", "status_reason", "created_at", "updated_at")