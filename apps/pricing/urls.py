from django.urls import path

from .currencies import views as currency_views
from .taxes import views as tax_views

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
]