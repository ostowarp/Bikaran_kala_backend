from django.db import migrations


def copy_bank_accounts(apps, schema_editor):
    """شبا و نام صاحب حساب هر اطلاعات حقوقی را به یک حساب پیش‌فرض کپی می‌کند.

    چیزی از SellerLegalInfo حذف نمی‌شود. اجرای دوباره حساب تکراری نمی‌سازد.
    """
    SellerLegalInfo = apps.get_model("sellers", "SellerLegalInfo")
    SellerBankAccount = apps.get_model("sellers", "SellerBankAccount")
    for info in SellerLegalInfo.objects.all().iterator():
        SellerBankAccount.objects.get_or_create(
            seller_id=info.seller_id,
            sheba=info.sheba,
            defaults={
                "holder_name": info.account_holder_name,
                "is_default": True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("sellers", "0004_seller_bank_account"),
    ]

    operations = [
        migrations.RunPython(copy_bank_accounts, migrations.RunPython.noop),
    ]