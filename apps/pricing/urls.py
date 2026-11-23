from django.urls import path

from .currencies import views as currency_views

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
]