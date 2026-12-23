from django.urls import path

from .online.views import (
    OnlineCheckoutPlaceView,
    OnlineCheckoutPreviewView,
    OnlineOrderCancelView,
    OnlinePlatformOrderCancelView,
    OnlineStoreOrderCancelView,
)
from .platform.views import PlatformPrintSettingsView, PlatformProfileView
from .purchases.views import (
    PurchaseInvoiceDetailView,
    PurchaseInvoiceListCreateView,
    PurchaseInvoiceReceiveView,
)
from .sales.views import (
    SaleInvoiceDetailView,
    SaleInvoiceListCreateView,
)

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
    path(
        "stores/<int:pk>/purchase-invoices/",
        PurchaseInvoiceListCreateView.as_view(),
        name="store-purchase-invoice-list-create",
    ),
    path(
        "stores/<int:pk>/purchase-invoices/<int:invoice_id>/",
        PurchaseInvoiceDetailView.as_view(),
        name="store-purchase-invoice-detail",
    ),
    path(
        "stores/<int:pk>/purchase-invoices/<int:invoice_id>/receive/",
        PurchaseInvoiceReceiveView.as_view(),
        name="store-purchase-invoice-receive",
    ),
    path(
        "stores/<int:pk>/sale-invoices/",
        SaleInvoiceListCreateView.as_view(),
        name="store-sale-invoice-list-create",
    ),
    path(
        "stores/<int:pk>/sale-invoices/<int:invoice_id>/",
        SaleInvoiceDetailView.as_view(),
        name="store-sale-invoice-detail",
    ),
    path(
        "online-checkout/preview/",
        OnlineCheckoutPreviewView.as_view(),
        name="online-checkout-preview",
    ),
    path(
        "online-checkout/place/",
        OnlineCheckoutPlaceView.as_view(),
        name="online-checkout-place",
    ),
    path(
        "online-orders/<int:invoice_id>/cancel/",
        OnlineOrderCancelView.as_view(),
        name="online-order-cancel",
    ),
    path(
        "stores/<int:pk>/online-orders/<int:invoice_id>/cancel/",
        OnlineStoreOrderCancelView.as_view(),
        name="store-online-order-cancel",
    ),
    path(
        "admin/online-orders/<int:invoice_id>/cancel/",
        OnlinePlatformOrderCancelView.as_view(),
        name="admin-online-order-cancel",
    ),
]