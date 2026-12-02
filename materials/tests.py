"""
Тесты приложения materials: CRUD курсов и уроков, права доступа
(аноним, владелец, модератор), связь уроков с курсом.
"""

import io
import shutil
import tempfile

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from materials.models import Course, Lesson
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
        self.assertEqual(r.json()[0]["title"], "Python")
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
        self.assertEqual(len(r.json()), 1)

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

    def test_count_updates_and_list_uses_three_queries(self):
        # 1 запрос — проверка группы «Модераторы», 2 — курсы, 3 — уроки (prefetch)
        Lesson.objects.create(title="Урок 4", course=self.course)
        with self.assertNumQueries(3):
            data = self.client.get("/courses/").json()
        counts = {course["title"]: course["lessons_count"] for course in data}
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
        self.assertEqual(len(self.client.get("/courses/").json()), 1)
        self.assertEqual(len(self.client.get("/lessons/").json()), 1)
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
        self.assertEqual(self.client.get("/courses/").json(), [])
        self.assertEqual(self.client.get("/lessons/").json(), [])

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
