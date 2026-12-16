"""
Фоновые задачи приложения users (Celery).

block_inactive_users — периодическая задача celery-beat (раз в сутки,
config/settings.py → CELERY_BEAT_SCHEDULE): блокирует пользователей,
которые не заходили больше месяца.
"""

from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from users.models import User

# Сколько дней без входа считается неактивностью
INACTIVE_DAYS = 30


@shared_task
def block_inactive_users():
    """Снимает is_active с пользователей, не заходивших более месяца.

    Обновление выполняется одним запросом (batch), а не по одному.
    Возвращает количество заблокированных."""
    threshold = timezone.now() - timedelta(days=INACTIVE_DAYS)
    return User.objects.filter(last_login__lt=threshold, is_active=True).update(is_active=False)
