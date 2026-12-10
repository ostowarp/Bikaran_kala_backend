"""JSON API views for customers and suppliers."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query

from . import access, selectors, services
from .serializers import (
    PartyCreateSerializer,
    PartyQuerySerializer,
    PartySerializer,
    PartyUpdateSerializer,
)


def _authorize_other_create_role(user, store, role, data):
    if role == selectors.ROLE_CUSTOMER:
        own_field = "is_customer"
        other_field = "is_supplier"
        other_role = selectors.ROLE_SUPPLIER
    else:
        own_field = "is_supplier"
        other_field = "is_customer"
        other_role = selectors.ROLE_CUSTOMER

    # The service returns the proper 400 error for this invalid request.
    if data.get(own_field, True) is False:
        return

    if data.get(other_field, False) is True:
        access.require_role_permission(
            user,
            store,
            other_role,
            "create",
        )


def _authorize_other_update_role(user, store, role, party, data):
    if role == selectors.ROLE_CUSTOMER:
        other_field = "is_supplier"
        other_role = selectors.ROLE_SUPPLIER
    else:
        other_field = "is_customer"
        other_role = selectors.ROLE_CUSTOMER
    # Only a real change of the other role needs its permission.
    if other_field not in data:
        return
    if data[other_field] == getattr(party, other_field):
        return
    access.require_role_permission(user, store, other_role, "update")


def _get_party_or_404(store, party_id, role):
    party = selectors.get_party(store, party_id, role=role)
    if party is None:
        raise NotFound("طرف‌حساب پیدا نشد.")
    return party


class PartyListCreateView(APIView):
    parser_classes = [JSONParser]
    role = None

    @extend_schema(
        parameters=[PartyQuerySerializer],
        responses={200: PartySerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(
            request.user,
            pk,
            access.permission_code(self.role, "view"),
        )
        query = read_query(PartyQuerySerializer, request)
        rows = selectors.list_parties(
            store,
            role=self.role,
            search=query.get("search"),
            kind=query.get("kind"),
            is_active=query.get("is_active"),
            tag=query.get("tag"),
        )
        return paginate(request, rows, PartySerializer)

    @extend_schema(
        request=PartyCreateSerializer,
        responses={201: PartySerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(
            request.user,
            pk,
            access.permission_code(self.role, "create"),
        )
        serializer = PartyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        _authorize_other_create_role(
            request.user,
            store,
            self.role,
            data,
        )
        party = services.create_party(
            actor=request.user,
            store=store,
            role=self.role,
            data=data,
        )
        return Response(
            PartySerializer(party).data,
            status=status.HTTP_201_CREATED,
        )


class PartyDetailView(APIView):
    parser_classes = [JSONParser]
    role = None

    @extend_schema(responses={200: PartySerializer})
    def get(self, request, pk, party_id):
        store = get_store_with_permission(
            request.user,
            pk,
            access.permission_code(self.role, "view"),
        )
        party = _get_party_or_404(store, party_id, self.role)
        return Response(PartySerializer(party).data)

    @extend_schema(
        request=PartyUpdateSerializer,
        responses={200: PartySerializer},
    )
    def patch(self, request, pk, party_id):
        store = get_store_with_permission(
            request.user,
            pk,
            access.permission_code(self.role, "update"),
        )
        party = _get_party_or_404(store, party_id, self.role)
        serializer = PartyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _authorize_other_update_role(
            request.user,
            store,
            self.role,
            party,
            data,
        )
        party = services.update_party(
            actor=request.user,
            party=party,
            data=data,
        )
        return Response(PartySerializer(party).data)


class PartyActiveView(APIView):
    parser_classes = [JSONParser]
    role = None
    is_active = None

    @extend_schema(request=None, responses={200: PartySerializer})
    def post(self, request, pk, party_id):
        store = get_store_with_permission(
            request.user,
            pk,
            access.permission_code(self.role, "update"),
        )
        party = _get_party_or_404(store, party_id, self.role)
        party = services.set_party_active(
            actor=request.user,
            party=party,
            is_active=self.is_active,
        )
        return Response(PartySerializer(party).data)


class CustomerListCreateView(PartyListCreateView):
    role = selectors.ROLE_CUSTOMER


class CustomerDetailView(PartyDetailView):
    role = selectors.ROLE_CUSTOMER


class CustomerActivateView(PartyActiveView):
    role = selectors.ROLE_CUSTOMER
    is_active = True


class CustomerDeactivateView(PartyActiveView):
    role = selectors.ROLE_CUSTOMER
    is_active = False


class SupplierListCreateView(PartyListCreateView):
    role = selectors.ROLE_SUPPLIER


class SupplierDetailView(PartyDetailView):
    role = selectors.ROLE_SUPPLIER


class SupplierActivateView(PartyActiveView):
    role = selectors.ROLE_SUPPLIER
    is_active = True


class SupplierDeactivateView(PartyActiveView):
    role = selectors.ROLE_SUPPLIER
    is_active = False