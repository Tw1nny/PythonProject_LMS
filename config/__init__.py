# Приложение Celery загружается вместе с Django, чтобы @shared_task
# в приложениях работали корректно.
from config.celery import app as celery_app

__all__ = ("celery_app",)
