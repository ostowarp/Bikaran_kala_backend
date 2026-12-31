"""Services for coupon validation, calculation, and application."""
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.discounts.models import Coupon, CouponRedemption
from apps.invoices import rules

from . import coupon_selectors


class CouponError(Exception):
    """Coupon validation errors."""
    pass


def _check_coupon_basic(coupon, buyer, order_subtotal, at=None):
    """Basic coupon validation checks."""
    at = at or timezone.now()

    if not (coupon.is_active and
            (coupon.starts_at is None or coupon.starts_at <= at) and
            (coupon.ends_at is None or coupon.ends_at > at)):
        raise CouponError("کد تخفیف معتبر نیست یا منقضی شده است.")

    if order_subtotal < coupon.min_order_amount:
        raise CouponError(f"حداقل مبلغ سفارش برای این کوپن {coupon.min_order_amount:,} ریال است.")

    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        raise CouponError("سقف استفاده از این کوپن تمام شده است.")

    if coupon.max_uses_per_user is not None:
        user_uses = CouponRedemption.objects.filter(
            coupon=coupon, buyer=buyer
        ).count()
        if user_uses >= coupon.max_uses_per_user:
            raise CouponError("شما قبلاً از سقف استفاده این کوپن برخوردار شده‌اید.")

    return True


def _check_coupon_target(coupon, lines, at=None):
    """Validate coupon target matches order lines."""
    if coupon.target_type == Coupon.Target.ORDER:
        return True

    if coupon.target_type == Coupon.Target.STORE:
        target_store_id = coupon.target_store_id
        if not any(line["seller_store"].pk == target_store_id for line in lines):
            raise CouponError("این کوپن فقط برای خرید از فروشگاه مشخصی معتبر است.")
        return True

    if coupon.target_type == Coupon.Target.PRODUCT:
        target_product_id = coupon.target_product_id
        if not any(line["variant"].product_id == target_product_id for line in lines):
            raise CouponError("این کوپن فقط برای خرید کالاهای مشخصی معتبر است.")
        return True

    if coupon.target_type == Coupon.Target.CATEGORY:
        target_category_id = coupon.target_category_id
        for line in lines:
            product = line["variant"].product
            cat = product.category
            while cat is not None:
                if cat.pk == target_category_id:
                    return True
                cat = cat.parent
        raise CouponError("این کوپن فقط برای خرید از دسته‌بندی مشخصی معتبر است.")

    return False


def _calculate_coupon_discount(coupon, applicable_lines_total):
    """Calculate coupon discount amount."""
    if coupon.discount_type == Coupon.DiscountType.PERCENT:
        amount = applicable_lines_total * coupon.percent // 100
    else:
        amount = coupon.fixed_amount

    if coupon.max_discount_amount is not None:
        amount = min(amount, coupon.max_discount_amount)

    amount = min(amount, applicable_lines_total)
    return amount


def validate_and_calculate_coupon(code, buyer, lines, order_subtotal, at=None):
    """Validate coupon and calculate discount. Returns (coupon, discount_amount)."""
    at = at or timezone.now()
    code = code.upper()

    coupon = coupon_selectors.get_coupon_by_code(code, at)
    if coupon is None:
        raise CouponError("کد تخفیف یافت نشد یا منقضی شده است.")

    _check_coupon_basic(coupon, buyer, order_subtotal, at)
    _check_coupon_target(coupon, lines, at)

    applicable_total = coupon_selectors._applicable_lines_total(coupon, lines)
    discount_amount = _calculate_coupon_discount(coupon, applicable_total)

    return coupon, discount_amount


@transaction.atomic
def apply_coupon(actor, invoice, coupon, discount_amount, at=None):
    """Record coupon usage and update counter (inside transaction)."""
    at = at or timezone.now()

    Coupon.objects.filter(pk=coupon.pk).update(used_count=F("used_count") + 1)
    coupon.refresh_from_db()

    CouponRedemption.objects.create(
        coupon=coupon,
        invoice=invoice,
        buyer=actor,
        discount_amount=discount_amount,
    )
    return coupon


@transaction.atomic
def revoke_coupon_redemption(redemption):
    """Revoke coupon usage (on invoice/line cancellation)."""
    coupon = redemption.coupon
    Coupon.objects.filter(pk=coupon.pk).update(used_count=F("used_count") - 1)
    redemption.delete()


def create_coupon(actor, scope, store, **data):
    """Create a new coupon."""
    code = data["code"].upper()

    if Coupon.objects.filter(code=code).exists():
        raise ValidationError({"code": "این کد قبلاً استفاده شده است."})

    # Validate target ownership for store scope
    if scope == Coupon.Scope.STORE:
        target_type = data.get("target_type")
        if target_type == Coupon.Target.PRODUCT:
            target_product = data.get("target_product")
            if target_product and target_product.created_by_store != store:
                raise ValidationError({"target_product": "کالای هدف باید متعلق به این فروشگاه باشد."})
        elif target_type == Coupon.Target.STORE:
            target_store = data.get("target_store")
            if target_store and target_store != store:
                raise ValidationError({"target_store": "فروشگاه هدف باید همین فروشگاه باشد."})

    coupon = Coupon.objects.create(
        code=code,
        scope=scope,
        store=store,
        created_by=actor,
        **{k: v for k, v in data.items() if k != "code"},
    )
    return coupon


def update_coupon(coupon, actor, **data):
    """Update coupon (allowed fields only)."""
    allowed = {
        "percent", "fixed_amount", "max_discount_amount", "min_order_amount",
        "max_uses", "max_uses_per_user", "starts_at", "ends_at", "is_active",
    }
    update_fields = set(data.keys()) & allowed
    for key, value in data.items():
        if key in allowed:
            setattr(coupon, key, value)
    if update_fields:
        update_fields.add("updated_at")
        coupon.save(update_fields=list(update_fields))
    return coupon