from .models import AuditLog

_FORBIDDEN_WORDS = ("password", "token")


def _check_metadata(metadata):
    for key in metadata:
        lowered = str(key).lower()
        if any(word in lowered for word in _FORBIDDEN_WORDS):
            raise ValueError(f"metadata key '{key}' is not allowed in audit logs.")


def get_client_ip(request):
    """فقط REMOTE_ADDR؛ هدر X-Forwarded-For قابل جعل است و اعتماد نمی‌کنیم."""
    return request.META.get("REMOTE_ADDR") or None


def log_event(
    *,
    action,
    actor=None,
    store=None,
    target=None,
    metadata=None,
    ip_address=None,
):
    """یک رویداد را ثبت می‌کند. باید داخل همان تراکنشِ کار اصلی صدا زده شود."""
    if not action:
        raise ValueError("action is required.")

    metadata = metadata or {}
    _check_metadata(metadata)

    if actor is not None and getattr(actor, "pk", None) is None:
        actor = None

    target_type = ""
    target_id = ""
    if target is not None:
        target_type = target._meta.label_lower
        target_id = str(target.pk)

    return AuditLog.objects.create(
        actor=actor,
        action=action,
        store_id=store.pk if store is not None else None,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata,
        ip_address=ip_address,
    )