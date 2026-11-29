from apps.stores.models import BusinessCategory


def list_active_business_categories():
    """انواع کسب‌وکار فعال، به ترتیب نمایش (sort_order و بعد id)."""
    return BusinessCategory.objects.filter(is_active=True).order_by("sort_order", "id")
