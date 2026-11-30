from apps.sellers.models import SellerDocument


def list_seller_documents(seller):
    return SellerDocument.objects.filter(seller=seller).order_by("id")


def get_seller_document(seller, document_id):
    return SellerDocument.objects.filter(seller=seller, pk=document_id).first()