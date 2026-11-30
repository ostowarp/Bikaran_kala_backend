from django.urls import path

from .attributes import views as admin_views
from .categories import views as category_views
from .categories import attribute_views as category_attribute_views
from .brands import views as brand_views
from .brands import seller_views as seller_brand_views
from .products import views as product_views
from .products import variant_views
from .products import spec_views
from .products import barcode_views
from .products import seller_views as seller_product_views
from .categories import form_views as category_form_views
from .products import seller_spec_views
from .products import seller_variant_views
from .products import seller_barcode_views
from .products import image_views
from .products import seller_image_views
from .store_products import views as store_product_views
from .store_products import price_views as store_price_views
from .store_products import category_views as store_category_views
from .marketplace import views as marketplace_views
from .marketplace import store_views as marketplace_store_views
from .marketplace import search_views as marketplace_search_views
urlpatterns = [
    path("admin/catalog/units/", admin_views.UnitListCreateView.as_view(), name="catalog-unit-list"),
    path("admin/catalog/units/<int:unit_id>/", admin_views.UnitDetailView.as_view(), name="catalog-unit-detail"),
    path("admin/catalog/attributes/", admin_views.AttributeListCreateView.as_view(), name="catalog-attribute-list"),
    path("admin/catalog/attributes/<int:attribute_id>/", admin_views.AttributeDetailView.as_view(), name="catalog-attribute-detail"),
    path("admin/catalog/attributes/<int:attribute_id>/options/", admin_views.OptionListCreateView.as_view(), name="catalog-option-list"),
    path("admin/catalog/attributes/<int:attribute_id>/options/<int:option_id>/", admin_views.OptionDetailView.as_view(), name="catalog-option-detail"),
    # Category Urls:
    path("admin/catalog/categories/", category_views.CategoryListCreateView.as_view(), name="catalog-category-list"),
    path("admin/catalog/categories/<int:category_id>/", category_views.CategoryDetailView.as_view(), name="catalog-category-detail"),
    path("admin/catalog/categories/<int:category_id>/attributes/", category_attribute_views.CategoryAttributeListCreateView.as_view(), name="catalog-category-attribute-list"),
    path("admin/catalog/categories/<int:category_id>/attributes/<int:link_id>/", category_attribute_views.CategoryAttributeDetailView.as_view(), name="catalog-category-attribute-detail"),
    path("admin/catalog/categories/<int:category_id>/effective-attributes/", category_attribute_views.EffectiveCategoryAttributesView.as_view(), name="catalog-category-effective-attributes"),
    # Brands Urls:
    path("admin/catalog/brands/", brand_views.BrandListCreateView.as_view(), name="catalog-brand-list"),
    path("admin/catalog/brands/<int:brand_id>/", brand_views.BrandDetailView.as_view(), name="catalog-brand-detail"),
    path("admin/catalog/brand-requests/", brand_views.BrandRequestListView.as_view(), name="catalog-brand-request-list"),
    path("admin/catalog/brand-requests/<int:request_id>/", brand_views.BrandRequestDetailView.as_view(), name="catalog-brand-request-detail"),
    path("admin/catalog/brand-requests/<int:request_id>/approve/", brand_views.BrandRequestApproveView.as_view(), name="catalog-brand-request-approve"),
    path("admin/catalog/brand-requests/<int:request_id>/reject/", brand_views.BrandRequestRejectView.as_view(), name="catalog-brand-request-reject"),
    # Brand list for logged-in users:
    path("catalog/brands/", seller_brand_views.SellerBrandListView.as_view(), name="seller-brand-list"),
    path("stores/<int:store_id>/brand-requests/", seller_brand_views.StoreBrandRequestListCreateView.as_view(), name="store-brand-request-list"),
    path("admin/catalog/products/", product_views.ProductListCreateView.as_view(), name="catalog-product-list"),
    path("admin/catalog/products/<int:product_id>/", product_views.ProductDetailView.as_view(), name="catalog-product-detail"),
    path(
        "admin/catalog/products/<int:product_id>/approve/",
        product_views.ProductApproveView.as_view(),
        name="catalog-product-approve",
    ),
    
    path(
        "admin/catalog/products/<int:product_id>/variants/",
        variant_views.VariantCreateView.as_view(),
        name="catalog-variant-create",
    ),
    path(
        "admin/catalog/variants/<int:variant_id>/",
        variant_views.VariantDetailView.as_view(),
        name="catalog-variant-detail",
    ),
    path(
        "admin/catalog/variants/<int:variant_id>/options/",
        variant_views.VariantOptionsView.as_view(),
        name="catalog-variant-options",
    ),
    path(
        "admin/catalog/variants/<int:variant_id>/set-default/",
        variant_views.VariantSetDefaultView.as_view(),
        name="catalog-variant-set-default",
    ),
    path(
        "admin/catalog/products/<int:product_id>/specs/",
        spec_views.ProductSpecsView.as_view(),
        name="catalog-product-specs",
    ),
    
    # barcode
        path(
        "admin/catalog/products/<int:product_id>/barcodes/",
        barcode_views.ProductBarcodeCreateView.as_view(),
        name="catalog-product-barcode-create",
    ),
    path(
        "admin/catalog/barcodes/<int:barcode_id>/",
        barcode_views.BarcodeDetailView.as_view(),
        name="catalog-barcode-detail",
    ),
    path(
        "admin/catalog/variants/<int:variant_id>/barcodes/",
        barcode_views.VariantBarcodeCreateView.as_view(),
        name="catalog-variant-barcode-create",
    ),
    path(
        "admin/catalog/variants/<int:variant_id>/barcodes/<int:barcode_id>/",
        barcode_views.VariantBarcodeDetailView.as_view(),
        name="catalog-variant-barcode-detail",
    ),

    # Product images:
    path(
        "admin/catalog/products/<int:product_id>/images/",
        image_views.ProductImageCreateView.as_view(),
        name="catalog-product-image-create",
    ),
    path(
        "admin/catalog/images/<int:image_id>/",
        image_views.ProductImageDetailView.as_view(),
        name="catalog-image-detail",
    ),
    path(
        "admin/catalog/images/<int:image_id>/main/",
        image_views.ProductImageSetMainView.as_view(),
        name="catalog-image-main",
    ),
    
    # Seller products (read):
    path(
        "stores/<int:store_id>/catalog/products/",
        seller_product_views.StoreProductListView.as_view(),
        name="store-catalog-product-list",
    ),
    path(
        "stores/<int:store_id>/catalog/products/by-barcode/",
        seller_product_views.StoreProductByBarcodeView.as_view(),
        name="store-catalog-product-by-barcode",
    ),
    path(
        "stores/<int:store_id>/catalog/products/<int:product_id>/",
        seller_product_views.StoreProductDetailView.as_view(),
        name="store-catalog-product-detail",
    ),

    # Seller category form:
    path(
        "stores/<int:store_id>/catalog/categories/<int:category_id>/form/",
        category_form_views.StoreCategoryFormView.as_view(),
        name="seller-category-form",
    ),

    # Seller product specs:
    path(
        "stores/<int:store_id>/catalog/products/<int:product_id>/specs/",
        seller_spec_views.StoreProductSpecsView.as_view(),
        name="store-catalog-product-specs",
    ),

    # Seller product variants:
    path(
        "stores/<int:store_id>/catalog/products/<int:product_id>/variants/",
        seller_variant_views.StoreVariantCreateView.as_view(),
        name="store-catalog-variant-create",
    ),
    path(
        "stores/<int:store_id>/catalog/variants/<int:variant_id>/",
        seller_variant_views.StoreVariantDetailView.as_view(),
        name="store-catalog-variant-detail",
    ),
    path(
        "stores/<int:store_id>/catalog/variants/<int:variant_id>/options/",
        seller_variant_views.StoreVariantOptionsView.as_view(),
        name="store-catalog-variant-options",
    ),
    path(
        "stores/<int:store_id>/catalog/variants/<int:variant_id>/set-default/",
        seller_variant_views.StoreVariantSetDefaultView.as_view(),
        name="store-catalog-variant-set-default",
    ),
    # Seller product images:
    path(
        "stores/<int:store_id>/catalog/products/<int:product_id>/images/",
        seller_image_views.StoreProductImageCreateView.as_view(),
        name="store-catalog-product-image-create",
    ),
    path(
        "stores/<int:store_id>/catalog/images/<int:image_id>/",
        seller_image_views.StoreProductImageDetailView.as_view(),
        name="store-catalog-image-detail",
    ),
    path(
        "stores/<int:store_id>/catalog/images/<int:image_id>/main/",
        seller_image_views.StoreProductImageSetMainView.as_view(),
        name="store-catalog-image-main",
    ),

    # Seller product barcodes:
    path(
        "stores/<int:store_id>/catalog/products/<int:product_id>/barcodes/",
        seller_barcode_views.StoreProductBarcodeCreateView.as_view(),
        name="store-catalog-product-barcode-create",
    ),
    path(
        "stores/<int:store_id>/catalog/barcodes/<int:barcode_id>/",
        seller_barcode_views.StoreBarcodeDetailView.as_view(),
        name="store-catalog-barcode-detail",
    ),
    path(
        "stores/<int:store_id>/catalog/variants/<int:variant_id>/barcodes/",
        seller_barcode_views.StoreVariantBarcodeCreateView.as_view(),
        name="store-catalog-variant-barcode-create",
    ),
    path(
        "stores/<int:store_id>/catalog/variants/<int:variant_id>/barcodes/<int:barcode_id>/",
        seller_barcode_views.StoreVariantBarcodeDetailView.as_view(),
        name="store-catalog-variant-barcode-detail",
    ),
        # Store products (POS):
    path(
        "stores/<int:store_id>/store-products/",
        store_product_views.StoreProductListCreateView.as_view(),
        name="store-product-list",
    ),
    path(
        "stores/<int:store_id>/store-products/by-barcode/",
        store_product_views.StoreProductScanView.as_view(),
        name="store-product-by-barcode",
    ),
    path(
        "stores/<int:store_id>/store-products/<int:store_product_id>/",
        store_product_views.StoreProductItemView.as_view(),
        name="store-product-detail",
    ),
    path(
        "stores/<int:store_id>/catalog/lookup/",
        store_product_views.CatalogLookupView.as_view(),
        name="store-catalog-lookup",
    ),
    # Store product prices:
    path(
        "stores/<int:store_id>/store-products/<int:store_product_id>/prices/history/",
        store_price_views.StorePriceHistoryView.as_view(),
        name="store-product-price-history",
    ),
    path(
        "stores/<int:store_id>/store-products/<int:store_product_id>/prices/<str:kind>/",
        store_price_views.StorePriceView.as_view(),
        name="store-product-price",
    ),
    # Store categories:
    path(
        "stores/<int:store_id>/store-categories/",
        store_category_views.StoreCategoryListCreateView.as_view(),
        name="store-category-list",
    ),
    path(
        "stores/<int:store_id>/store-categories/<int:category_id>/",
        store_category_views.StoreCategoryDetailView.as_view(),
        name="store-category-detail",
    ),
    path(
        "marketplace/products/",
        marketplace_views.MarketplaceProductListView.as_view(),
        name="marketplace-product-list",
    ),
    path(
        "marketplace/products/<int:product_id>/",
        marketplace_views.MarketplaceProductDetailView.as_view(),
        name="marketplace-product-detail",
    ),
    path(
        "marketplace/stores/",
        marketplace_store_views.MarketplaceStoreListView.as_view(),
        name="marketplace-store-list",
    ),
    path(
        "marketplace/store-filters/",
        marketplace_store_views.MarketplaceStoreFiltersView.as_view(),
        name="marketplace-store-filters",
    ),
    path(
        "marketplace/search/",
        marketplace_search_views.MarketplaceSearchView.as_view(),
        name="marketplace-search",
    ),
    path(
        "marketplace/filters/",
        marketplace_views.MarketplaceFilterOptionsView.as_view(),
        name="marketplace-filters",
    ),

]