from django.urls import path

from .audit_views import StoreAuditLogListView

urlpatterns = [
    path(
        "stores/<int:store_id>/audit-logs/",
        StoreAuditLogListView.as_view(),
        name="store-audit-logs",
    ),
]