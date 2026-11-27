from rest_framework import serializers

from apps.catalog.models import (
    CatalogProduct,
    PriceHistory,
    PriceKind,
    ProductVariant,
    StorePrice,
    StoreProduct,
)
from apps.catalog.products.serializers import (
    OptionValueSerializer,
    SpecValueSerializer,
    VariantSerializer,
)
from apps.pricing.models import Currency


def _plain(value):
    """مبلغ را بدون صفرهای آخر و بدون نماد علمی به متن تبدیل می‌کند."""
    return None if value is None else format(value.normalize(), "f")


class CurrencyBriefSerializer(serializers.ModelSerializer):
    """ارز به‌صورت خلاصه (بدون نرخ، تا کوئری اضافه نزند)."""

    class Meta:
        model = Currency
        fields = ["id", "code", "symbol", "decimal_places"]
        read_only_fields = fields


class StorePriceSerializer(serializers.ModelSerializer):
    amount = serializers.SerializerMethodField()
    currency = CurrencyBriefSerializer(read_only=True)

    class Meta:
        model = StorePrice
        fields = ["amount", "currency", "updated_at"]
        read_only_fields = fields

    def get_amount(self, obj):
        return _plain(obj.amount)


class PriceHistorySerializer(serializers.ModelSerializer):
    old_amount = serializers.SerializerMethodField()
    new_amount = serializers.SerializerMethodField()
    old_currency = CurrencyBriefSerializer(read_only=True)
    new_currency = CurrencyBriefSerializer(read_only=True)

    class Meta:
        model = PriceHistory
        fields = [
            "id", "kind", "old_amount", "old_currency", "new_amount",
            "new_currency", "changed_by", "created_at",
        ]
        read_only_fields = fields

    def get_old_amount(self, obj):
        return _plain(obj.old_amount)

    def get_new_amount(self, obj):
        return _plain(obj.new_amount)


class StoreProductProductSerializer(serializers.ModelSerializer):
    """اطلاعات پایهٔ کالای مشترک. بدون وضعیت و بدون سازنده."""

    brand_name = serializers.CharField(
        source="brand.name", read_only=True, allow_null=True
    )
    category_name = serializers.CharField(
        source="category.name", read_only=True, allow_null=True
    )
    unit_name = serializers.CharField(
        source="unit.name", read_only=True, allow_null=True
    )

    class Meta:
        model = CatalogProduct
        fields = [
            "id", "name", "brand", "brand_name", "category", "category_name",
            "unit", "unit_name",
        ]
        read_only_fields = fields


class StoreProductSerializer(serializers.ModelSerializer):
    """کالای فروشگاه: فقط داده‌های همین فروشگاه. بدون created_by.

    ویو باید `can_see_purchase` را در context بدهد. اگر ندهد، قیمت خرید
    نمایش داده نمی‌شود.
    """

    variant = VariantSerializer(read_only=True)
    product = StoreProductProductSerializer(source="variant.product", read_only=True)
    prices = serializers.SerializerMethodField()
    store_categories = serializers.SerializerMethodField()
    tax_class = serializers.SerializerMethodField()

    class Meta:
        model = StoreProduct
        fields = [
            "id", "sku", "is_active", "online_enabled", "created_at", "updated_at",
            "variant", "product", "prices", "store_categories",
            "tax_class", "warranty_days", "warranty_provider",
        ]
        read_only_fields = fields

    def get_prices(self, obj):
        can_see_purchase = self.context.get("can_see_purchase", False)
        by_kind = {price.kind: price for price in obj.prices.all()}
        result = {}
        for kind in PriceKind.values:
            if kind == PriceKind.PURCHASE and not can_see_purchase:
                continue
            price = by_kind.get(kind)
            result[kind] = StorePriceSerializer(price).data if price else None
        return result
    def get_store_categories(self, obj):
        """دسته‌های شخصی همین کالا (دستهٔ غیرفعال‌شده هم نشان داده می‌شود)."""
        return [
            {"id": link.store_category_id, "name": link.store_category.name}
            for link in obj.category_links.all()
        ]
    def get_tax_class(self, obj):
        if obj.tax_class_id is None:
            return None
        return {"id": obj.tax_class_id, "name": obj.tax_class.name}


class LookupVariantSerializer(serializers.ModelSerializer):
    """واریانت در نتیجهٔ جستجوی کل پلتفرم؛ با already_added برای همین فروشگاه.

    ویو باید `added_ids` (مجموعهٔ شناسهٔ واریانت‌های اضافه‌شده) را در context بدهد.
    """

    option_values = OptionValueSerializer(many=True, read_only=True)
    already_added = serializers.SerializerMethodField()

    class Meta:
        model = ProductVariant
        fields = ["id", "name", "is_default", "option_values", "already_added"]
        read_only_fields = fields

    def get_already_added(self, obj):
        return obj.pk in self.context["added_ids"]


class LookupProductSerializer(StoreProductProductSerializer):
    """فقط اطلاعات پایه برای فروشندهٔ دیگر: بدون id کالا، بدون وضعیت و سازنده.

    ویو باید `variants` (فهرست واریانت‌های قابل‌نمایش) و `added_ids` را
    در context بدهد.
    """

    variants = serializers.SerializerMethodField()
    spec_values = SpecValueSerializer(many=True, read_only=True)

    class Meta(StoreProductProductSerializer.Meta):
        fields = [
            name for name in StoreProductProductSerializer.Meta.fields if name != "id"
        ] + ["description", "spec_values", "variants"]
        read_only_fields = fields

    def get_variants(self, obj):
        return LookupVariantSerializer(
            self.context["variants"], many=True, context=self.context
        ).data