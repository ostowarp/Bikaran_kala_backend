from django.urls import path

from . import admin_views, category_views

urlpatterns = [
    path("admin/catalog/units/", admin_views.UnitListCreateView.as_view(), name="catalog-unit-list"),
    path("admin/catalog/units/<int:unit_id>/", admin_views.UnitDetailView.as_view(), name="catalog-unit-detail"),
    path("admin/catalog/attributes/", admin_views.AttributeListCreateView.as_view(), name="catalog-attribute-list"),
    path("admin/catalog/attributes/<int:attribute_id>/", admin_views.AttributeDetailView.as_view(), name="catalog-attribute-detail"),
    path("admin/catalog/attributes/<int:attribute_id>/options/", admin_views.OptionListCreateView.as_view(), name="catalog-option-list"),
    path("admin/catalog/attributes/<int:attribute_id>/options/<int:option_id>/", admin_views.OptionDetailView.as_view(), name="catalog-option-detail"),
    path("admin/catalog/categories/", category_views.CategoryListCreateView.as_view(), name="catalog-category-list"),
    path("admin/catalog/categories/<int:category_id>/", category_views.CategoryDetailView.as_view(), name="catalog-category-detail"),
]