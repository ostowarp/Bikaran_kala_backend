from django.urls import path

from .platform_admin.views import (
    AdminStoreDetailView,
    AdminStoreListView,
    AdminStoreStatusView,
)
from .profile.views import StoreDetailView, StoreListCreateView

urlpatterns = [
    path("stores/", StoreListCreateView.as_view(), name="store-list-create"),
    path("stores/<int:pk>/", StoreDetailView.as_view(), name="store-detail"),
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