from django.db import migrations

# (code, name, symbol, allows_decimal, sort_order)
UNITS = [
    ("piece", "عدد", "عدد", False, 10),
    ("kg", "کیلوگرم", "kg", True, 20),
    ("g", "گرم", "g", True, 30),
    ("liter", "لیتر", "L", True, 40),
    ("meter", "متر", "m", True, 50),
    ("pack", "بسته", "بسته", False, 60),
    ("pair", "جفت", "جفت", False, 70),
    ("gb", "گیگابایت", "GB", True, 80),
    ("tb", "ترابایت", "TB", True, 90),
    ("inch", "اینچ", "in", True, 100),
    ("watt", "وات", "W", True, 110),
]


def seed_units(apps, schema_editor):
    Unit = apps.get_model("catalog", "Unit")
    for code, name, symbol, allows_decimal, sort_order in UNITS:
        Unit.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "symbol": symbol,
                "allows_decimal": allows_decimal,
                "sort_order": sort_order,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]

    operations = [migrations.RunPython(seed_units, migrations.RunPython.noop)]