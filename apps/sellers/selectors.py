from .models import Seller


def get_seller_by_owner(user):
    return Seller.objects.filter(owner=user).first()