"""
Фоновые задачи приложения materials (Celery).

send_course_update_notification — рассылка писем подписчикам курса
о его обновлении. Вызывается из CourseViewSet.perform_update (только
если курс не обновлялся больше 4 часов).
"""

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from materials.models import Course


@shared_task
def send_course_update_notification(course_id):
    """Отправляет письмо об обновлении курса всем его подписчикам.

    Возвращает количество отправленных писем."""
    course = Course.objects.prefetch_related("subscriptions__user").get(pk=course_id)
    sent = 0
    for subscription in course.subscriptions.all():
        send_mail(
            subject=f'Курс «{course.title}» обновлён',
            message=f"Здравствуйте!\n\nВ курсе «{course.title}» появились новые материалы. Загляните!",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.user.email],
            fail_silently=True,
        )
        sent += 1
    return sent
