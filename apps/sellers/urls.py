from django.urls import path

from .platform_admin.views import (
    AdminSellerDetailView,
    AdminSellerListView,
    AdminSellerStatusView,
)
from .documents.views import (
    SellerDocumentDetailView,
    SellerDocumentFileView,
    SellerDocumentListCreateView,
)
from .profile.views import (
    SellerLegalInfoView,
    SellerMeView,
    SellerRegisterView,
    SellerSubmitReviewView,
)

urlpatterns = [
    path("sellers/register/", SellerRegisterView.as_view(), name="seller-register"),
    path("sellers/me/", SellerMeView.as_view(), name="seller-me"),
    path(
        "sellers/me/legal-info/",
        SellerLegalInfoView.as_view(),
        name="seller-legal-info",
    ),
    path(
        "sellers/me/submit/",
        SellerSubmitReviewView.as_view(),
        name="seller-submit-review",
    ),
    path(
        "sellers/me/documents/",
        SellerDocumentListCreateView.as_view(),
        name="seller-document-list",
    ),
    path(
        "sellers/me/documents/<int:document_id>/",
        SellerDocumentDetailView.as_view(),
        name="seller-document-detail",
    ),
    path(
        "sellers/me/documents/<int:document_id>/file/",
        SellerDocumentFileView.as_view(),
        name="seller-document-file",
    ),
    path("admin/sellers/", AdminSellerListView.as_view(), name="admin-seller-list"),
    path(
        "admin/sellers/<int:seller_id>/",
        AdminSellerDetailView.as_view(),
        name="admin-seller-detail",
    ),
    path(
        "admin/sellers/<int:seller_id>/status/",
        AdminSellerStatusView.as_view(),
        name="admin-seller-status",
    ),
]