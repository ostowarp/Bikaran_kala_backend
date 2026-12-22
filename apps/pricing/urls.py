from django.urls import path

from .currencies import views as currency_views
from .store_settings import views as settings_views
from .currencies import seller_views as currency_seller_views
from .taxes import views as tax_views
from .shipping import views as shipping_views
from .shipping import settings_views as shipping_settings_views
from .shipping.tipax import settings_views as tipax_settings_views
from .shipping.tipax import city_report_views as tipax_city_report_views
from .shipping.tipax import shipment_views as tipax_shipment_views
from .shipping.tipax import shipment_refresh_views as tipax_refresh_views
from .shipping.tipax import shipment_cancel_views as tipax_cancel_views

urlpatterns = [
    path(
        "admin/pricing/currencies/",
        currency_views.CurrencyListCreateView.as_view(),
        name="pricing-currency-list",
    ),
    path(
        "admin/pricing/currencies/<int:currency_id>/",
        currency_views.CurrencyDetailView.as_view(),
        name="pricing-currency-detail",
    ),
    path(
        "admin/pricing/currencies/<int:currency_id>/rates/",
        currency_views.ExchangeRateListCreateView.as_view(),
        name="pricing-currency-rate-list",
    ),
    path(
        "stores/<int:store_id>/tax-classes/",
        tax_views.TaxClassListCreateView.as_view(),
        name="pricing-tax-class-list",
    ),
    path(
        "stores/<int:store_id>/tax-classes/<int:tax_class_id>/",
        tax_views.TaxClassDetailView.as_view(),
        name="pricing-tax-class-detail",
    ),
    path(
        "stores/<int:store_id>/tax-classes/<int:tax_class_id>/rates/",
        tax_views.TaxRateListCreateView.as_view(),
        name="pricing-tax-rate-list",
    ),
    path(
    "stores/<int:store_id>/pricing-settings/",
    settings_views.StorePricingSettingsView.as_view(),
    name="pricing-settings-detail",
    ),
    path(
        "stores/<int:store_id>/pricing/currencies/",
        currency_seller_views.StoreCurrencyListView.as_view(),
        name="pricing-store-currency-list",
    ),
    path(
        "admin/shipping/rates/",
        shipping_views.ShippingRateListCreateView.as_view(),
        name="shipping-rate-list",
    ),
    path(
        "admin/shipping/rates/<int:rate_id>/",
        shipping_views.ShippingRateDetailView.as_view(),
        name="shipping-rate-detail",
    ),
    path(
        "admin/shipping/settings/",
        shipping_settings_views.ShippingSettingsView.as_view(),
        name="shipping-settings",
    ),
    path(
        "admin/shipping/tipax/settings/",
        tipax_settings_views.TipaxSettingsView.as_view(),
        name="tipax-settings",
    ),
    path(
        "admin/shipping/tipax/sync/",
        tipax_settings_views.TipaxSyncView.as_view(),
        name="tipax-sync",
    ),
    path(
        "admin/shipping/tipax/city-report/",
        tipax_city_report_views.TipaxCityReportView.as_view(),
        name="tipax-city-report",
    ),
    path(
        "stores/<int:store_id>/invoices/<int:invoice_id>/tipax-shipment/",
        tipax_shipment_views.TipaxShipmentView.as_view(),
        name="tipax-shipment",
    ),
    path(
        "stores/<int:store_id>/invoices/<int:invoice_id>/"
        "tipax-shipment/refresh/",
        tipax_refresh_views.TipaxShipmentRefreshView.as_view(),
        name="tipax-shipment-refresh",
    ),
    path(
        "stores/<int:store_id>/invoices/<int:invoice_id>/"
        "tipax-shipment/cancel/",
        tipax_cancel_views.TipaxShipmentCancelView.as_view(),
        name="tipax-shipment-cancel",
    ),
]