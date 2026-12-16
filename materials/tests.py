"""
Тесты приложения materials: CRUD курсов и уроков, права доступа
(аноним, владелец, модератор), связь уроков с курсом.
"""

import io
import shutil
import tempfile

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from materials.models import Course, Lesson, Subscription
from users.models import User

TEMP_MEDIA = tempfile.mkdtemp()

PASSWORD = "Str0ng-Pass-2026"


def make_image(name="preview.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "green").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def create_user(email, **extra):
    return User.objects.create_user(email, PASSWORD, **extra)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class CourseAPITests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = create_user("owner@example.com")
        self.client.force_authenticate(self.user)
        self.course = Course.objects.create(title="Python", description="Основы", owner=self.user)

    def test_anonymous_rejected(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/courses/").status_code, 401)
        self.assertEqual(self.client.get(f"/courses/{self.course.pk}/").status_code, 401)

    def test_list_and_retrieve(self):
        r = self.client.get("/courses/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.json()["results"][0]["title"], "Python")
        r = self.client.get(f"/courses/{self.course.pk}/")
        self.assertEqual(r.json()["description"], "Основы")

    def test_create_with_preview(self):
        r = self.client.post("/courses/", {"title": "Django", "description": "DRF", "preview": make_image()},
                             format="multipart")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.json())
        self.assertTrue(r.json()["preview"].endswith(".png"))
        self.assertEqual(Course.objects.count(), 2)

    def test_owner_set_on_create(self):
        r = self.client.post("/courses/", {"title": "Django"}, format="json")
        self.assertEqual(r.status_code, 201, r.json())
        self.assertEqual(Course.objects.get(pk=r.json()["id"]).owner, self.user)

    def test_update(self):
        r = self.client.put(f"/courses/{self.course.pk}/", {"title": "Python 2", "description": "Новое"})
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        r = self.client.patch(f"/courses/{self.course.pk}/", {"title": "Python 3"})
        self.assertEqual(r.json()["title"], "Python 3")
        self.assertEqual(r.json()["description"], "Новое")

    def test_delete(self):
        r = self.client.delete(f"/courses/{self.course.pk}/")
        self.assertEqual(r.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Course.objects.exists())

    def test_validation(self):
        r = self.client.post("/courses/", {"description": "без названия"})
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("title", r.json())


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class LessonAPITests(APITestCase):
    def setUp(self):
        self.user = create_user("owner@example.com")
        self.client.force_authenticate(self.user)
        self.course = Course.objects.create(title="Python", owner=self.user)
        self.lesson = Lesson.objects.create(title="Переменные", course=self.course,
                                            video_url="https://youtube.com/watch?v=1", owner=self.user)

    def test_crud(self):
        r = self.client.get("/lessons/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["results"]), 1)

        r = self.client.post("/lessons/create/", {
            "title": "Циклы", "description": "for и while", "video_url": "https://youtube.com/watch?v=2",
            "course": self.course.pk, "preview": make_image("lesson.png"),
        }, format="multipart")
        self.assertEqual(r.status_code, 201, r.json())
        lesson_id = r.json()["id"]
        self.assertEqual(Lesson.objects.get(pk=lesson_id).owner, self.user)

        r = self.client.get(f"/lessons/{lesson_id}/")
        self.assertEqual(r.json()["course"], self.course.pk)

        r = self.client.patch(f"/lessons/{lesson_id}/update/", {"title": "Циклы и условия"})
        self.assertEqual(r.json()["title"], "Циклы и условия")
        r = self.client.put(f"/lessons/{lesson_id}/update/",
                            {"title": "Циклы", "course": self.course.pk, "video_url": ""})
        self.assertEqual(r.status_code, 200, r.json())

        r = self.client.delete(f"/lessons/{lesson_id}/delete/")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.client.get(f"/lessons/{lesson_id}/").status_code, 404)

    def test_validation(self):
        r = self.client.post("/lessons/create/", {"title": "Без курса", "video_url": "не ссылка"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("course", r.json())
        self.assertIn("video_url", r.json())

    def test_lessons_deleted_with_course(self):
        self.client.delete(f"/courses/{self.course.pk}/")
        self.assertFalse(Lesson.objects.exists())


class CourseLessonsFieldsTests(APITestCase):
    def setUp(self):
        self.user = create_user("owner@example.com")
        self.client.force_authenticate(self.user)
        self.course = Course.objects.create(title="Python", owner=self.user)
        self.empty = Course.objects.create(title="Пустой курс", owner=self.user)
        for title in ("Урок 1", "Урок 2", "Урок 3"):
            Lesson.objects.create(title=title, course=self.course, owner=self.user)

    def test_lessons_count_and_lessons_in_one_serializer(self):
        data = self.client.get(f"/courses/{self.course.pk}/").json()
        self.assertEqual(data["lessons_count"], 3)
        self.assertEqual([lesson["title"] for lesson in data["lessons"]], ["Урок 1", "Урок 2", "Урок 3"])
        self.assertEqual(data["lessons"][0]["course"], self.course.pk)

        empty = self.client.get(f"/courses/{self.empty.pk}/").json()
        self.assertEqual(empty["lessons_count"], 0)
        self.assertEqual(empty["lessons"], [])

    def test_count_updates_and_list_uses_five_queries(self):
        # 1 — проверка группы «Модераторы», 2 — COUNT для пагинации,
        # 3 — курсы, 4 — уроки, 5 — подписки пользователя (prefetch)
        Lesson.objects.create(title="Урок 4", course=self.course)
        with self.assertNumQueries(5):
            data = self.client.get("/courses/").json()
        counts = {course["title"]: course["lessons_count"] for course in data["results"]}
        self.assertEqual(counts, {"Python": 4, "Пустой курс": 0})

    def test_lessons_field_is_read_only(self):
        r = self.client.post("/courses/", {"title": "Новый", "lessons": [{"title": "x"}]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["lessons_count"], 0)


class ModeratorPermissionTests(APITestCase):
    """Модератор видит и редактирует любые курсы и уроки, но не создаёт и не удаляет их."""

    def setUp(self):
        self.owner = create_user("owner@example.com")
        self.moderator = create_user("moder@example.com")
        self.moderator.groups.add(Group.objects.create(name="Модераторы"))
        self.course = Course.objects.create(title="Python", owner=self.owner)
        self.lesson = Lesson.objects.create(title="Переменные", course=self.course, owner=self.owner)
        self.client.force_authenticate(self.moderator)

    def test_moderator_sees_all_courses_and_lessons(self):
        self.assertEqual(len(self.client.get("/courses/").json()["results"]), 1)
        self.assertEqual(len(self.client.get("/lessons/").json()["results"]), 1)
        self.assertEqual(self.client.get(f"/courses/{self.course.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/lessons/{self.lesson.pk}/").status_code, 200)

    def test_moderator_can_update_course_and_lesson(self):
        r = self.client.patch(f"/courses/{self.course.pk}/", {"title": "Python Pro"})
        self.assertEqual(r.status_code, 200, r.json())
        r = self.client.patch(f"/lessons/{self.lesson.pk}/update/", {"title": "Переменные и типы"})
        self.assertEqual(r.status_code, 200, r.json())

    def test_moderator_cannot_create_course_or_lesson(self):
        r = self.client.post("/courses/", {"title": "Новый курс"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/lessons/create/", {"title": "Новый урок", "course": self.course.pk}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_moderator_cannot_delete_course_or_lesson(self):
        self.assertEqual(self.client.delete(f"/courses/{self.course.pk}/").status_code, 403)
        self.assertEqual(self.client.delete(f"/lessons/{self.lesson.pk}/delete/").status_code, 403)
        self.assertTrue(Course.objects.exists())
        self.assertTrue(Lesson.objects.exists())


class OwnerPermissionTests(APITestCase):
    """Обычный пользователь работает только со своими курсами и уроками."""

    def setUp(self):
        self.owner = create_user("owner@example.com")
        self.other = create_user("other@example.com")
        self.course = Course.objects.create(title="Python", owner=self.owner)
        self.lesson = Lesson.objects.create(title="Переменные", course=self.course, owner=self.owner)
        self.client.force_authenticate(self.other)

    def test_foreign_objects_hidden_from_lists(self):
        self.assertEqual(self.client.get("/courses/").json()["results"], [])
        self.assertEqual(self.client.get("/lessons/").json()["results"], [])

    def test_foreign_course_not_found(self):
        self.assertEqual(self.client.get(f"/courses/{self.course.pk}/").status_code, 404)
        self.assertEqual(self.client.patch(f"/courses/{self.course.pk}/", {"title": "X"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/courses/{self.course.pk}/").status_code, 404)

    def test_foreign_lesson_forbidden(self):
        self.assertEqual(self.client.get(f"/lessons/{self.lesson.pk}/").status_code, 403)
        self.assertEqual(self.client.patch(f"/lessons/{self.lesson.pk}/update/", {"title": "X"}).status_code, 403)
        self.assertEqual(self.client.delete(f"/lessons/{self.lesson.pk}/delete/").status_code, 403)

    def test_owner_can_create_and_manage_own(self):
        r = self.client.post("/courses/", {"title": "Мой курс"}, format="json")
        self.assertEqual(r.status_code, 201, r.json())
        course_id = r.json()["id"]
        self.assertEqual(r.json()["owner"], self.other.pk)
        r = self.client.post("/lessons/create/", {"title": "Мой урок", "course": course_id}, format="json")
        self.assertEqual(r.status_code, 201, r.json())
        lesson_id = r.json()["id"]
        self.assertEqual(self.client.delete(f"/lessons/{lesson_id}/delete/").status_code, 204)
        self.assertEqual(self.client.delete(f"/courses/{course_id}/").status_code, 204)


class VideoUrlValidatorTests(APITestCase):
    """В поле video_url урока разрешены только ссылки на youtube.com."""

    def setUp(self):
        self.user = create_user("owner@example.com")
        self.client.force_authenticate(self.user)
        self.course = Course.objects.create(title="Python", owner=self.user)

    def create_lesson(self, video_url):
        return self.client.post("/lessons/create/", {
            "title": "Урок", "course": self.course.pk, "video_url": video_url,
        }, format="json")

    def test_youtube_links_allowed(self):
        for url in ("https://youtube.com/watch?v=1", "https://www.youtube.com/watch?v=2",
                    "https://m.youtube.com/watch?v=3", "https://youtu.be/abc123"):
            r = self.create_lesson(url)
            self.assertEqual(r.status_code, 201, f"{url}: {r.content}")

    def test_foreign_links_rejected(self):
        for url in ("https://rutube.ru/video/1/", "https://stepik.org/lesson/1",
                    "https://my-site.ru/video.mp4"):
            r = self.create_lesson(url)
            self.assertEqual(r.status_code, 400, url)
            self.assertIn("video_url", r.json())
            self.assertIn("youtube.com", r.json()["video_url"][0])

    def test_empty_url_allowed(self):
        r = self.create_lesson("")
        self.assertEqual(r.status_code, 201, r.json())

    def test_update_validated_too(self):
        lesson = Lesson.objects.create(title="Урок", course=self.course, owner=self.user)
        r = self.client.patch(f"/lessons/{lesson.pk}/update/", {"video_url": "https://vimeo.com/1"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("video_url", r.json())


class SubscriptionTests(APITestCase):
    """Подписка на курс: переключение, сообщения, признак в курсе."""

    def setUp(self):
        self.user = create_user("student@example.com")
        self.other = create_user("other@example.com")
        self.course = Course.objects.create(title="Python", owner=self.user)
        self.client.force_authenticate(self.user)

    def test_subscribe_and_unsubscribe(self):
        r = self.client.post("/subscriptions/", {"course": self.course.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual(r.json()["message"], "подписка добавлена")
        self.assertTrue(Subscription.objects.filter(user=self.user, course=self.course).exists())

        r = self.client.post("/subscriptions/", {"course": self.course.pk}, format="json")
        self.assertEqual(r.json()["message"], "подписка удалена")
        self.assertFalse(Subscription.objects.filter(user=self.user, course=self.course).exists())

    def test_is_subscribed_in_course(self):
        self.assertFalse(self.client.get(f"/courses/{self.course.pk}/").json()["is_subscribed"])
        Subscription.objects.create(user=self.user, course=self.course)
        self.assertTrue(self.client.get(f"/courses/{self.course.pk}/").json()["is_subscribed"])
        # в списке курсов признак тоже присутствует
        data = self.client.get("/courses/").json()["results"]
        self.assertTrue(data[0]["is_subscribed"])

    def test_subscription_unique_per_user_and_course(self):
        from django.db import IntegrityError, transaction

        Subscription.objects.create(user=self.user, course=self.course)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Subscription.objects.create(user=self.user, course=self.course)

    def test_unknown_course_returns_404(self):
        r = self.client.post("/subscriptions/", {"course": 9999}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_anonymous_cannot_subscribe(self):
        self.client.force_authenticate(user=None)
        r = self.client.post("/subscriptions/", {"course": self.course.pk}, format="json")
        self.assertEqual(r.status_code, 401)


class PaginationTests(APITestCase):
    """Пагинация списков курсов и уроков."""

    def setUp(self):
        self.user = create_user("owner@example.com")
        self.client.force_authenticate(self.user)
        self.course = Course.objects.create(title="Python", owner=self.user)
        for i in range(1, 13):  # 12 уроков при page_size=10 по умолчанию
            Lesson.objects.create(title=f"Урок {i}", course=self.course, owner=self.user)

    def test_lessons_default_page_size(self):
        data = self.client.get("/lessons/").json()
        self.assertEqual(data["count"], 12)
        self.assertEqual(len(data["results"]), 10)
        self.assertIsNotNone(data["next"])
        self.assertIsNone(data["previous"])

    def test_lessons_custom_page_size_and_page(self):
        data = self.client.get("/lessons/?page_size=5").json()
        self.assertEqual(len(data["results"]), 5)
        page2 = self.client.get("/lessons/?page_size=5&page=2").json()
        self.assertEqual(len(page2["results"]), 5)
        self.assertNotEqual(data["results"][0]["id"], page2["results"][0]["id"])

    def test_page_size_capped_by_max_page_size(self):
        data = self.client.get("/lessons/?page_size=1000").json()
        self.assertLessEqual(len(data["results"]), 50)

    def test_courses_paginated(self):
        for i in range(11):  # всего 12 курсов
            Course.objects.create(title=f"Курс {i}", owner=self.user)
        data = self.client.get("/courses/").json()
        self.assertEqual(data["count"], 12)
        self.assertEqual(len(data["results"]), 10)
        page2 = self.client.get("/courses/?page=2").json()
        self.assertEqual(len(page2["results"]), 2)


class CourseUpdateNotificationTests(APITestCase):
    """Письмо подписчикам при обновлении курса — только если курс
    не обновлялся больше 4 часов, и строго после сохранения."""

    def setUp(self):
        self.owner = create_user("owner@example.com")
        self.subscriber = create_user("sub@example.com")
        self.course = Course.objects.create(title="Python", owner=self.owner)
        Subscription.objects.create(user=self.subscriber, course=self.course)
        self.client.force_authenticate(self.owner)

    @patch("materials.views.send_course_update_notification.delay")
    def test_notification_sent_when_course_stale(self, mock_delay):
        Course.objects.filter(pk=self.course.pk).update(
            updated_at=timezone.now() - timedelta(hours=5)
        )
        r = self.client.patch(f"/courses/{self.course.pk}/", {"title": "Python 2"})
        self.assertEqual(r.status_code, 200, r.json())
        mock_delay.assert_called_once_with(self.course.pk)

    @patch("materials.views.send_course_update_notification.delay")
    def test_no_notification_when_recently_updated(self, mock_delay):
        r = self.client.patch(f"/courses/{self.course.pk}/", {"title": "Python 2"})
        self.assertEqual(r.status_code, 200, r.json())
        mock_delay.assert_not_called()


class SendCourseUpdateNotificationTaskTests(APITestCase):
    """Сама задача рассылки: письма уходят только подписчикам курса."""

    def setUp(self):
        self.owner = create_user("owner@example.com")
        self.sub1 = create_user("sub1@example.com")
        self.sub2 = create_user("sub2@example.com")
        self.outsider = create_user("outsider@example.com")
        self.course = Course.objects.create(title="Python", owner=self.owner)
        Subscription.objects.create(user=self.sub1, course=self.course)
        Subscription.objects.create(user=self.sub2, course=self.course)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_task_sends_emails_to_subscribers(self):
        from django.core import mail

        from materials.tasks import send_course_update_notification

        sent = send_course_update_notification(self.course.pk)
        self.assertEqual(sent, 2)
        self.assertEqual(len(mail.outbox), 2)
        recipients = sorted(msg.to[0] for msg in mail.outbox)
        self.assertEqual(recipients, ["sub1@example.com", "sub2@example.com"])
        self.assertIn("Python", mail.outbox[0].subject)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_no_subscribers_no_emails(self):
        Subscription.objects.all().delete()
        from django.core import mail

        from materials.tasks import send_course_update_notification

        self.assertEqual(send_course_update_notification(self.course.pk), 0)
        self.assertEqual(mail.outbox, [])
