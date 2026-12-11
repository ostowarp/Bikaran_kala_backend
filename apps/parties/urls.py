from django.urls import path

from .views import (
    CustomerActivateView,
    CustomerDeactivateView,
    CustomerDetailView,
    CustomerListCreateView,
    SupplierActivateView,
    SupplierDeactivateView,
    SupplierDetailView,
    SupplierListCreateView,
)

urlpatterns = [
    path(
        "stores/<int:pk>/customers/",
        CustomerListCreateView.as_view(),
        name="store-customer-list-create",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/",
        CustomerDetailView.as_view(),
        name="store-customer-detail",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/activate/",
        CustomerActivateView.as_view(),
        name="store-customer-activate",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/deactivate/",
        CustomerDeactivateView.as_view(),
        name="store-customer-deactivate",
    ),
    path(
        "stores/<int:pk>/suppliers/",
        SupplierListCreateView.as_view(),
        name="store-supplier-list-create",
    ),
    path(
        "stores/<int:pk>/suppliers/<int:party_id>/",
        SupplierDetailView.as_view(),
        name="store-supplier-detail",
    ),
    path(
        "stores/<int:pk>/suppliers/<int:party_id>/activate/",
        SupplierActivateView.as_view(),
        name="store-supplier-activate",
    ),
    path(
        "stores/<int:pk>/suppliers/<int:party_id>/deactivate/",
        SupplierDeactivateView.as_view(),
        name="store-supplier-deactivate",
    ),
]