from django.contrib import admin

from .models import BusinessCategory, Store


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "seller", "slug", "phone_number", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("name", "slug", "phone_number", "seller__name")
    raw_id_fields = ("seller",)
    readonly_fields = ("created_at", "updated_at")
    exclude = ("stamp",)


@admin.register(BusinessCategory)
class BusinessCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    ordering = ("sort_order", "id")

    def has_delete_permission(self, request, obj=None):
        return False
