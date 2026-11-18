from django.contrib import admin

from .models import Store


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "seller", "slug", "phone_number", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("name", "slug", "phone_number", "seller__name")
    raw_id_fields = ("seller",)
    readonly_fields = ("created_at", "updated_at")