from apps.catalog.models import Attribute, AttributeOption, CategoryAttribute

from .attribute_selectors import effective_links


def get_category_form(category):
    """فرم دسته برای فروشنده: مشخصات و ویژگی‌های تنوع.

    دسته باید با get_category گرفته شده باشد تا والدها بدون کوئری اضافه
    خوانده شوند. فقط ردیف‌ها و گزینه‌های فعال برمی‌گردند.
    """
    links = effective_links(category)
    option_attribute_ids = {
        link.attribute_id
        for link in links
        if link.attribute.value_type in Attribute.OPTION_TYPES
    }
    options_by_attribute = {}
    if option_attribute_ids:
        options = AttributeOption.objects.filter(
            attribute_id__in=option_attribute_ids, is_active=True
        )
        for option in options:
            options_by_attribute.setdefault(option.attribute_id, []).append(option)
    form = {"category": category, "specs": [], "variants": []}
    for link in links:
        row = {
            "attribute": link.attribute,
            "is_required": link.is_required,
            "options": options_by_attribute.get(link.attribute_id, []),
        }
        if link.role == CategoryAttribute.Role.VARIANT:
            form["variants"].append(row)
        else:
            form["specs"].append(row)
    return form