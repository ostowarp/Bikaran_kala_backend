from apps.sellers.models import Seller, SellerLegalInfo


def get_seller_by_owner(user):
    return Seller.objects.select_related("legal_info").filter(owner=user).first()


def get_seller_legal_info(seller):
    return SellerLegalInfo.objects.filter(seller=seller).first()