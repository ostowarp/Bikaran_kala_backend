from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm

from .identifiers import normalize_phone_number
from .models import User


class CustomUserCreationForm(BaseUserCreationForm):
    class Meta:
        model = User
        fields = ("phone_number", "email")

    def clean_phone_number(self) -> str | None:
        # قبل از اعتبارسنجی مدل، قالب‌های مختلف شماره را استاندارد می‌کنیم
        value = self.cleaned_data.get("phone_number")
        return normalize_phone_number(value) if value else None


class CustomUserChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"

    def clean_phone_number(self) -> str | None:
        value = self.cleaned_data.get("phone_number")
        return normalize_phone_number(value) if value else None


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm

    ordering = ("-date_joined",)
    list_display = ("__str__", "full_name", "email", "is_staff", "is_active")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("phone_number", "email", "first_name", "last_name")
    readonly_fields = ("last_login", "date_joined")
    filter_horizontal = ("groups", "user_permissions")

    fieldsets = (
        (None, {"fields": ("phone_number", "email", "password")}),
        ("اطلاعات شخصی", {"fields": ("first_name", "last_name")}),
        ("تأیید هویت", {"fields": ("phone_verified_at", "email_verified_at")}),
        (
            "دسترسی‌ها",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("تاریخ‌ها", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone_number", "email", "password1", "password2"),
            },
        ),
    )