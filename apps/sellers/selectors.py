from .models import Seller, SellerLegalInfo


def get_seller_by_owner(user):
    return Seller.objects.select_related("legal_info").filter(owner=user).first()


def get_seller_legal_info(seller):
    return SellerLegalInfo.objects.filter(seller=seller).first()


def list_sellers_for_admin(*, status=None):
    queryset = Seller.objects.select_related("owner", "legal_info").order_by(
        "-created_at", "-id"
    )
    if status:
        queryset = queryset.filter(status=status)
    return queryset


def get_seller_by_id(seller_id):
    return (
        Seller.objects.select_related("owner", "legal_info")
        .filter(pk=seller_id)
        .first()
    )