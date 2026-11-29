from django.db import migrations

# (slug, name, sort_order)
BUSINESS_CATEGORIES = [
    ("grocery", "سوپرمارکت و خواربار", 10),
    ("fresh-produce", "میوه و تره بار", 20),
    ("clothing", "پوشاک", 30),
    ("bags-shoes", "کیف و کفش", 40),
    ("beauty-health", "آرایشی و بهداشتی", 50),
    ("digital", "موبایل و کالای دیجیتال", 60),
    ("home-appliances", "لوازم خانگی", 70),
    ("tools", "ابزار و یراق", 80),
    ("books-stationery", "کتاب و لوازم التحریر", 90),
    ("sports-travel", "ورزش و سفر", 100),
    ("toys", "اسباب بازی و سرگرمی", 110),
    ("auto", "خودرو و موتورسیکلت", 120),
    ("medical", "دارو و تجهیزات پزشکی", 130),
    ("other", "سایر", 999),
]


def seed_business_categories(apps, schema_editor):
    BusinessCategory = apps.get_model("stores", "BusinessCategory")
    for slug, name, sort_order in BUSINESS_CATEGORIES:
        BusinessCategory.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "sort_order": sort_order,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("stores", "0002_businesscategory")]

    operations = [
        migrations.RunPython(
            seed_business_categories, migrations.RunPython.noop
        )
    ]
    