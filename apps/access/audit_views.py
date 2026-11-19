"""API فقط‌خواندنی لاگ‌های یک فروشگاه."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers

from apps.core.models import AuditLog

from . import audit_selectors
from .permissions import get_store_with_permission

AUDIT_VIEW_PERMISSION = "audit.log.view"


class AuditLogSerializer(serializers.ModelSerializer):
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "action",
            "actor_id",
            "actor_name",
            "target_type",
            "target_id",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields

    def get_actor_name(self, obj):
        if obj.actor is None:
            return ""
        return f"{obj.actor.first_name} {obj.actor.last_name}".strip()


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="action",
            type=str,
            description="فیلتر دقیق روی نوع رویداد، مثل invitation.created",
        )
    ]
)
class StoreAuditLogListView(generics.ListAPIView):
    """فهرست لاگ‌های فروشگاه (نیاز به مجوز audit.log.view)."""

    serializer_class = AuditLogSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AuditLog.objects.none()
        store = get_store_with_permission(
            self.request.user, self.kwargs["store_id"], AUDIT_VIEW_PERMISSION
        )
        return audit_selectors.list_store_audit_logs(
            store, action=self.request.query_params.get("action")
        )