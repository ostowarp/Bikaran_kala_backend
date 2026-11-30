from apps.sellers.models import SellerDocument


def list_seller_documents(seller):
    return SellerDocument.objects.filter(seller=seller).order_by("id")


def get_seller_document(seller, document_id):
    return SellerDocument.objects.filter(seller=seller, pk=document_id).first()



def list_documents_for_admin(seller_id):
    return SellerDocument.objects.filter(seller_id=seller_id).order_by("id")


def get_document_for_admin(seller_id, document_id):
    return SellerDocument.objects.filter(seller_id=seller_id, pk=document_id).first()