from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pricing", "0002_seed_base_currency"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="taxrate",
            name="pricing_tax_rate_between_0_100",
        ),
        migrations.RenameField(
            model_name="taxrate",
            old_name="rate_percent",
            new_name="rate_percent_in_store",
        ),
        migrations.AlterField(
            model_name="taxrate",
            name="rate_percent_in_store",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=5,
                verbose_name="درصد مالیات حضوری",
            ),
        ),
        migrations.AddField(
            model_name="taxrate",
            name="rate_percent_online",
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=5,
                verbose_name="درصد مالیات آنلاین",
            ),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="taxrate",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    rate_percent_in_store__gte=0,
                    rate_percent_in_store__lte=100,
                ),
                name="pricing_tax_rate_in_store_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="taxrate",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    rate_percent_online__gte=0,
                    rate_percent_online__lte=100,
                ),
                name="pricing_tax_rate_online_range",
            ),
        ),
    ]