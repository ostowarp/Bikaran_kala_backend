from django.contrib import admin

from .models import Permission, PlatformMembership, Role, StoreMembership


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    # مجوزها در کد تعریف می‌شوند، پس از ادمین قابل تغییر نیستند
    list_display = ("code", "scope", "label")
    list_filter = ("scope",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name", "scope", "store", "is_system")
    list_filter = ("scope", "is_system")
    filter_horizontal = ("permissions",)
    raw_id_fields = ("store",)


@admin.register(StoreMembership)
class StoreMembershipAdmin(admin.ModelAdmin):
    list_display = ("store", "user", "role", "is_active")
    list_filter = ("is_active",)
    raw_id_fields = ("store", "user", "invited_by")


@admin.register(PlatformMembership)
class PlatformMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "is_active")
    raw_id_fields = ("user",)