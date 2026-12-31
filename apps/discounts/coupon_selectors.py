"""Selectors for coupon queries."""
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Category
from apps.discounts.models import Coupon


MAX_DEPTH = Category.MAX_DEPTH


def current_filter(now=None):
    """Filter for currently active coupons."""
    now = now or timezone.now()
    return Q(is_active=True) & (
        Q(starts_at__isnull=True) | Q(starts_at__lte=now)
    ) & (
        Q(ends_at__isnull=True) | Q(ends_at__gt=now)
    )


def _valid_coupons(scope, store_id=None, now=None):
    """Valid coupons for a scope (store/platform) - all coupons matching scope."""
    qs = Coupon.objects.all()
    if scope == Coupon.Scope.STORE:
        qs = qs.filter(scope=Coupon.Scope.STORE, store_id=store_id)
    else:
        qs = qs.filter(scope=Coupon.Scope.PLATFORM)
    return qs


def get_coupon_by_code(code, now=None):
    """Find a coupon by code (uppercase normalized)."""
    return Coupon.objects.filter(code=code.upper()).filter(current_filter(now)).first()


def get_store_coupon(store, coupon_id):
    """Get a store coupon by ID."""
    return Coupon.objects.filter(scope=Coupon.Scope.STORE, store=store, pk=coupon_id).first()


def get_platform_coupon(coupon_id):
    """Get a platform coupon by ID."""
    return Coupon.objects.filter(scope=Coupon.Scope.PLATFORM, pk=coupon_id).first()


def list_coupons(scope, store_id=None, target_type=None, active=None, search=None, now=None):
    """List coupons for admin."""
    qs = _valid_coupons(scope, store_id, now)
    if target_type:
        qs = qs.filter(target_type=target_type)
    if active is not None:
        if active:
            qs = qs.filter(current_filter(now))
        else:
            qs = qs.exclude(current_filter(now))
    if search:
        qs = qs.filter(code__icontains=search.upper())
    return qs.order_by("-created_at", "id")


def find_catalog_product(product_id):
    """Find a catalog product by ID."""
    from apps.catalog.models import CatalogProduct
    return CatalogProduct.objects.filter(pk=product_id).first()


def find_category(category_id):
    """Find a category by ID."""
    return Category.objects.filter(pk=category_id).first()


def find_store(store_id):
    """Find a store by ID."""
    from apps.stores.models import Store
    return Store.objects.filter(pk=store_id).first()


def _applicable_lines_total(coupon, lines):
    """Sum of line_total for lines matching the coupon target."""
    if coupon.target_type == Coupon.Target.ORDER:
        return sum(int(line["unit_price"]) * int(line["quantity"]) for line in lines)

    total = 0
    if coupon.target_type == Coupon.Target.STORE:
        target_id = coupon.target_store_id
        for line in lines:
            if line["seller_store"].pk == target_id:
                total += int(line["unit_price"]) * int(line["quantity"])
    elif coupon.target_type == Coupon.Target.PRODUCT:
        target_id = coupon.target_product_id
        for line in lines:
            if line["variant"].product_id == target_id:
                total += int(line["unit_price"]) * int(line["quantity"])
    elif coupon.target_type == Coupon.Target.CATEGORY:
        target_id = coupon.target_category_id
        for line in lines:
            product = line["variant"].product
            cat = product.category
            while cat is not None:
                if cat.pk == target_id:
                    total += int(line["unit_price"]) * int(line["quantity"])
                    break
                cat = cat.parent
    return total


def _get_applicable_lines(coupon, lines):
    """Return lines that match the coupon target."""
    if coupon.target_type == Coupon.Target.ORDER:
        return lines

    result = []
    if coupon.target_type == Coupon.Target.STORE:
        target_id = coupon.target_store_id
        for line in lines:
            if line["seller_store"].pk == target_id:
                result.append(line)
    elif coupon.target_type == Coupon.Target.PRODUCT:
        target_id = coupon.target_product_id
        for line in lines:
            if line["variant"].product_id == target_id:
                result.append(line)
    elif coupon.target_type == Coupon.Target.CATEGORY:
        target_id = coupon.target_category_id
        for line in lines:
            product = line["variant"].product
            cat = product.category
            while cat is not None:
                if cat.pk == target_id:
                    result.append(line)
                    break
                cat = cat.parent
    return result