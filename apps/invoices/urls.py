from django.urls import path

from .platform.views import PlatformPrintSettingsView, PlatformProfileView

urlpatterns = [
    path(
        "platform/invoice-profile/",
        PlatformProfileView.as_view(),
        name="platform-invoice-profile",
    ),
    path(
        "platform/invoice-print-settings/",
        PlatformPrintSettingsView.as_view(),
        name="platform-invoice-print-settings",
    ),
]