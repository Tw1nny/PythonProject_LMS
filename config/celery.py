"""
Инстанс Celery проекта LMS.

Брокер и бэкенд результатов — Redis, адреса берутся из .env
(CELERY_BROKER_URL, CELERY_RESULT_BACKEND в config/settings.py).

Запуск (Windows):
    celery -A config worker --loglevel=info --pool=solo
    celery -A config beat --loglevel=info
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")

# Настройки из config/settings.py с префиксом CELERY_
app.config_from_object("django.conf:settings", namespace="CELERY")

# Задачи ищутся в файлах tasks.py всех приложений из INSTALLED_APPS
app.autodiscover_tasks()
