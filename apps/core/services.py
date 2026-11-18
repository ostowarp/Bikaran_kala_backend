import logging

from django.db import DatabaseError, connection

logger = logging.getLogger(__name__)


def is_database_available() -> bool:
    """با یک کوئری ساده بررسی می‌کند دیتابیس پاسخ می‌دهد یا نه."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        # جزئیات خطا فقط در لاگ سرور ثبت می‌شود، نه در پاسخ API
        logger.exception("Database health check failed")
        return False
    return True