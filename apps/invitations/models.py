from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.accounts.identifiers import phone_number_validator


class InvitationStatus(models.TextChoices):
    PENDING = "pending", "در انتظار"
    ACCEPTED = "accepted", "پذیرفته‌شده"
    CANCELLED = "cancelled", "لغوشده"
    # «منقضی» ذخیره نمی‌شود: pending بودن + گذشتن expires_at یعنی منقضی


class Invitation(models.Model):
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    role = models.ForeignKey(
        "access.Role",
        on_delete=models.PROTECT,
        related_name="invitations",
    )
    phone_number = models.CharField(
        max_length=11,
        validators=[phone_number_validator],
    )
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(
        max_length=10,
        choices=InvitationStatus.choices,
        default=InvitationStatus.PENDING,
    )
    expires_at = models.DateTimeField()
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # برای هر شماره در هر فروشگاه فقط یک دعوت در انتظار
            models.UniqueConstraint(
                fields=["store", "phone_number"],
                condition=Q(status="pending"),
                name="unique_pending_invitation_per_store_phone",
            ),
        ]

    def __str__(self):
        return f"{self.phone_number} → {self.store_id} ({self.status})"