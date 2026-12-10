"""
Валидаторы приложения materials.

validate_youtube_url — разрешает ссылки только на youtube.com
(включая www.youtube.com, m.youtube.com и короткие youtu.be).
Ссылки на сторонние платформы и личные сайты отклоняются.
Подключается к полю сериализатора: validators=[validate_youtube_url].
"""

from urllib.parse import urlparse

from rest_framework.serializers import ValidationError

ALLOWED_VIDEO_HOSTS = ("youtube.com", "youtu.be")


def validate_youtube_url(value):
    """Проверяет, что ссылка ведёт на youtube.com (youtu.be)."""
    if not value:
        return  # пустая ссылка допустима — поле необязательное
    host = urlparse(value).netloc.lower()
    if not any(host == allowed or host.endswith(f".{allowed}") for allowed in ALLOWED_VIDEO_HOSTS):
        raise ValidationError(
            "Можно прикреплять только ссылки на youtube.com, "
            "ссылки на сторонние ресурсы запрещены."
        )
