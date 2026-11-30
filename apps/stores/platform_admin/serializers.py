from rest_framework import serializers

from apps.stores.models import Store, StoreStatus


class AdminStoreListSerializer(serializers.ModelSerializer):
    seller_id = serializers.IntegerField(read_only=True)
    seller_name = serializers.CharField(source="seller.name", read_only=True)
    seller_status = serializers.CharField(source="seller.status", read_only=True)

    class Meta:
        model = Store
        fields = [
            "id",
            "name",
            "slug",
            "phone_number",
            "status",
            "status_reason",
            "seller_id",
            "seller_name",
            "seller_status",
            "created_at",
        ]
        read_only_fields = fields


class AdminStoreDetailSerializer(AdminStoreListSerializer):
    owner_id = serializers.IntegerField(source="seller.owner_id", read_only=True)
    owner_name = serializers.SerializerMethodField()

    class Meta(AdminStoreListSerializer.Meta):
        fields = AdminStoreListSerializer.Meta.fields + [
            "address",
            "province",
            "city",
            "postal_code",
            "owner_id",
            "owner_name",
            "updated_at",
        ]
        read_only_fields = fields

    def get_owner_name(self, obj) -> str:
        owner = obj.seller.owner
        return f"{owner.first_name} {owner.last_name}".strip()


class AdminStoreStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[StoreStatus.ACTIVE, StoreStatus.SUSPENDED]
    )
    reason = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )
