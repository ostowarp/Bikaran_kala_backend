from rest_framework import serializers

from apps.catalog.models import Brand, BrandRequest



class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = [
            "id", "name", "slug", "logo_url", "short_description",
            "website", "is_active",
        ]
        read_only_fields = fields




class BrandCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    slug = serializers.CharField(max_length=100)
    logo_url = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    short_description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    website = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False, default=True)




class BrandUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    slug = serializers.CharField(max_length=100, required=False)
    logo_url = serializers.CharField(max_length=500, required=False, allow_blank=True)
    short_description = serializers.CharField(max_length=255, required=False, allow_blank=True)
    website = serializers.CharField(max_length=255, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)




class BrandRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrandRequest
        fields = [
            "id", "store", "requested_by", "proposed_name", "logo_url",
            "short_description", "website", "status", "reviewed_by",
            "reviewed_at", "rejection_reason", "brand", "created_at",
        ]
        read_only_fields = fields




class BrandRequestApproveSerializer(serializers.Serializer):
    slug = serializers.CharField(max_length=100)
    name = serializers.CharField(max_length=100, required=False)




class BrandRequestRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)



class SellerBrandRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrandRequest
        fields = [
            "id", "proposed_name", "logo_url", "short_description", "website",
            "status", "rejection_reason", "brand", "created_at",
        ]
        read_only_fields = fields


class SellerBrandRequestCreateSerializer(serializers.Serializer):
    proposed_name = serializers.CharField(max_length=100)
    logo = serializers.FileField(
        error_messages={
            "required": "بارگذاری لوگوی برند الزامی است.",
            "invalid": "لوگو باید یک فایل باشد.",
            "empty": "فایل لوگو خالی است.",
        }
    )
    short_description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    website = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
