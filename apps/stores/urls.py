from django.urls import path

from .business_categories.views import BusinessCategoryListView
from .platform_admin.views import (
    AdminStoreDetailView,
    AdminStoreListView,
    AdminStoreStatusView,
)
from .print_settings.views import StorePrintSettingsView
from .profile.views import StoreDetailView, StoreListCreateView
from .public.views import PublicStoreDetailView
from .stamp.views import StoreStampView

urlpatterns = [
    path("stores/", StoreListCreateView.as_view(), name="store-list-create"),
    path("stores/<int:pk>/", StoreDetailView.as_view(), name="store-detail"),
    path("stores/<int:pk>/stamp/", StoreStampView.as_view(), name="store-stamp"),
    path(
        "stores/<int:pk>/print-settings/",
        StorePrintSettingsView.as_view(),
        name="store-print-settings",
    ),
    path(
        "business-categories/",
        BusinessCategoryListView.as_view(),
        name="business-category-list",
    ),
    path(
        "marketplace/stores/<str:slug>/",
        PublicStoreDetailView.as_view(),
        name="store-public-detail",
    ),
    path("admin/stores/", AdminStoreListView.as_view(), name="admin-store-list"),
    path(
        "admin/stores/<int:store_id>/",
        AdminStoreDetailView.as_view(),
        name="admin-store-detail",
    ),
    path(
        "admin/stores/<int:store_id>/status/",
        AdminStoreStatusView.as_view(),
        name="admin-store-status",
    ),
]
