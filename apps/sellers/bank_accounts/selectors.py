from apps.sellers.models import SellerBankAccount


def list_bank_accounts(seller):
    return SellerBankAccount.objects.filter(seller=seller).order_by("id")


def get_bank_account(seller, account_id):
    return SellerBankAccount.objects.filter(seller=seller, pk=account_id).first()


def list_bank_accounts_for_admin(seller_id):
    return SellerBankAccount.objects.filter(seller_id=seller_id).order_by("id")