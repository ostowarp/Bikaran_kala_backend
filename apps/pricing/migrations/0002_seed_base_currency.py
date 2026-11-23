from django.db import migrations


def create_base_currency(apps, schema_editor):
    Currency = apps.get_model("pricing", "Currency")
    Currency.objects.get_or_create(
        code="IRR",
        defaults={
            "name": "ریال ایران",
            "symbol": "ریال",
            "decimal_places": 0,
            "is_base": True,
            "is_active": True,
        },
    )


def remove_base_currency(apps, schema_editor):
    Currency = apps.get_model("pricing", "Currency")
    Currency.objects.filter(code="IRR").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("pricing", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_base_currency, remove_base_currency),
    ]