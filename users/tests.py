"""
Тесты приложения users: модель, регистрация, JWT-авторизация,
профиль (свой/чужой), платежи.
"""

from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser
from rest_framework.test import APITestCase

from users.models import User

PASSWORD = "Str0ng-Pass-2026"


def create_user(email, password=PASSWORD, **extra):
    return User.objects.create_user(email, password, **extra)


class UserModelTests(APITestCase):
    def test_model(self):
        self.assertTrue(issubclass(User, AbstractBaseUser))
        self.assertEqual(User.USERNAME_FIELD, "email")
        fields = {f.name for f in User._meta.get_fields()}
        self.assertTrue({"phone", "city", "avatar", "first_name", "last_name", "is_active"} <= fields)
        self.assertNotIn("username", fields)
        user = create_user("Student@Example.com")
        self.assertEqual(user.email, "student@example.com")


class RegisterAPITests(APITestCase):
    def test_register(self):
        r = self.client.post("/users/register/", {"email": "new@example.com", "password": PASSWORD})
        self.assertEqual(r.status_code, 201, r.json())
        user = User.objects.get(email="new@example.com")
        self.assertNotEqual(user.password, PASSWORD)  # пароль хешируется
        self.assertNotIn("password", r.json())  # и не возвращается в ответе

    def test_register_duplicate_email(self):
        create_user("dup@example.com")
        r = self.client.post("/users/register/", {"email": "dup@example.com", "password": PASSWORD})
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.json())

    def test_register_short_password(self):
        r = self.client.post("/users/register/", {"email": "short@example.com", "password": "123"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("password", r.json())


class JWTAuthTests(APITestCase):
    def setUp(self):
        self.user = create_user("student@example.com")

    def test_login_returns_token_pair(self):
        r = self.client.post("/users/login/", {"email": "student@example.com", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.json())
        self.assertIn("access", r.json())
        self.assertIn("refresh", r.json())

    def test_access_token_authorizes_requests(self):
        token = self.client.post("/users/login/", {"email": "student@example.com", "password": PASSWORD}).json()["access"]
        r = self.client.get("/users/", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(r.status_code, 200)

    def test_refresh_token(self):
        refresh = self.client.post("/users/login/", {"email": "student@example.com", "password": PASSWORD}).json()["refresh"]
        r = self.client.post("/users/token/refresh/", {"refresh": refresh})
        self.assertEqual(r.status_code, 200, r.json())
        self.assertIn("access", r.json())

    def test_login_wrong_password(self):
        r = self.client.post("/users/login/", {"email": "student@example.com", "password": "wrong-pass"})
        self.assertEqual(r.status_code, 401)

    def test_anonymous_rejected_everywhere_except_auth(self):
        self.assertEqual(self.client.get("/users/").status_code, 401)
        self.assertEqual(self.client.get(f"/users/{self.user.pk}/").status_code, 401)
        self.assertEqual(self.client.get("/users/payments/").status_code, 401)
        self.assertEqual(self.client.get("/courses/").status_code, 401)
        self.assertEqual(self.client.get("/lessons/").status_code, 401)


class UserProfileAPITests(APITestCase):
    def setUp(self):
        self.user = create_user("student@example.com", first_name="Иван", last_name="Иванов")
        self.other = create_user("other@example.com")
        self.client.force_authenticate(self.user)

    def test_list_and_retrieve(self):
        self.assertEqual(self.client.get("/users/").status_code, 200)
        r = self.client.get(f"/users/{self.user.pk}/")
        self.assertEqual(r.json()["email"], "student@example.com")
        self.assertNotIn("password", r.json())

    def test_own_profile_has_last_name_and_payments(self):
        data = self.client.get(f"/users/{self.user.pk}/").json()
        self.assertEqual(data["last_name"], "Иванов")
        self.assertIn("payments", data)

    def test_foreign_profile_hides_last_name_and_payments(self):
        data = self.client.get(f"/users/{self.other.pk}/").json()
        self.assertNotIn("last_name", data)
        self.assertNotIn("payments", data)
        self.assertEqual(data["email"], "other@example.com")

    def test_update_own_profile(self):
        r = self.client.patch(f"/users/{self.user.pk}/", {"phone": "+7 999 123-45-67", "city": "Москва"})
        self.assertEqual(r.status_code, 200, r.json())
        self.user.refresh_from_db()
        self.assertEqual(self.user.city, "Москва")

    def test_update_foreign_profile_forbidden(self):
        r = self.client.patch(f"/users/{self.other.pk}/", {"city": "Владивосток"})
        self.assertEqual(r.status_code, 403)
        self.other.refresh_from_db()
        self.assertNotEqual(self.other.city, "Владивосток")

    def test_delete_own_profile(self):
        r = self.client.delete(f"/users/{self.user.pk}/")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_foreign_profile_forbidden(self):
        r = self.client.delete(f"/users/{self.other.pk}/")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.other.pk).exists())

    def test_cannot_change_password_or_rights(self):
        old_hash = self.user.password
        self.client.patch(f"/users/{self.user.pk}/", {"password": "x", "is_superuser": True})
        self.user.refresh_from_db()
        self.assertEqual(self.user.password, old_hash)
        self.assertFalse(self.user.is_superuser)


class PaymentTests(APITestCase):
    fixtures = ["users", "materials", "payments"]

    def setUp(self):
        self.client.force_authenticate(User.objects.get(pk=101))

    def ids(self, query=""):
        r = self.client.get(f"/users/payments/{query}")
        self.assertEqual(r.status_code, 200, r.content)
        return [payment["id"] for payment in r.json()]

    def test_model_fields(self):
        from django.db import models

        from users.models import Payment

        f = {field.name: field for field in Payment._meta.get_fields()}
        self.assertIs(f["user"].related_model, User)
        self.assertEqual(f["paid_course"].related_model._meta.label, "materials.Course")
        self.assertEqual(f["paid_lesson"].related_model._meta.label, "materials.Lesson")
        self.assertIsInstance(f["payment_date"], models.DateTimeField)
        self.assertIsInstance(f["amount"], models.DecimalField)
        self.assertEqual(set(dict(Payment.PaymentMethod.choices)), {"cash", "transfer", "stripe"})

    def test_fixtures_loaded(self):
        from users.models import Payment

        self.assertEqual(Payment.objects.count(), 8)

    def test_ordering_by_date(self):
        asc = self.ids("?ordering=payment_date")
        desc = self.ids("?ordering=-payment_date")
        self.assertEqual(asc, [101, 102, 103, 104, 105, 106, 107, 108])
        self.assertEqual(desc, list(reversed(asc)))
        self.assertEqual(self.ids(), desc)  # по умолчанию — сначала новые

    def test_filter_by_course_and_lesson(self):
        self.assertEqual(sorted(self.ids("?paid_course=101")), [101, 102])
        self.assertEqual(sorted(self.ids("?paid_course=102")), [104, 108])
        self.assertEqual(self.ids("?paid_lesson=104"), [103])
        self.assertEqual(self.ids("?paid_lesson=102"), [105])
        self.assertEqual(self.ids("?paid_lesson=101"), [])

    def test_filter_by_payment_method(self):
        self.assertEqual(sorted(self.ids("?payment_method=cash")), [102, 105, 106, 107])
        self.assertEqual(sorted(self.ids("?payment_method=transfer")), [101, 103, 104, 108])
        r = self.client.get("/users/payments/?payment_method=card")
        self.assertEqual(r.status_code, 400)

    def test_filters_combined(self):
        self.assertEqual(self.ids("?payment_method=cash&ordering=payment_date"), [102, 105, 106, 107])
        self.assertEqual(self.ids("?paid_course=102&payment_method=transfer"), [108, 104])

    def test_profile_payment_history(self):
        data = self.client.get("/users/101/").json()
        history = data["payments"]
        self.assertEqual([p["id"] for p in history], [107, 103, 101])
        lesson_payment = history[0]
        self.assertIsNone(lesson_payment["paid_course"])
        self.assertEqual(lesson_payment["paid_lesson"], {"id": 105, "title": "ViewSet и роутеры", "course": 102})
        self.assertEqual(lesson_payment["payment_method_display"], "Наличные")
        self.assertEqual(history[2]["paid_course"], {"id": 101, "title": "Python для начинающих"})

    def test_course_and_lesson_in_one_payment_forbidden(self):
        from django.db import IntegrityError, transaction

        from materials.models import Course, Lesson
        from users.models import Payment
        from users.serializers import PaymentSerializer

        serializer = PaymentSerializer(data={"user": 101, "paid_course": 101, "paid_lesson": 101,
                                             "amount": "100.00", "payment_method": "cash"})
        self.assertFalse(serializer.is_valid())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(user_id=101, paid_course=Course.objects.get(pk=101),
                                   paid_lesson=Lesson.objects.get(pk=101), amount=1, payment_method="cash")


class APIDocumentationTests(APITestCase):
    """Документация API (drf-spectacular) доступна и содержит эндпоинты."""

    def test_schema_available(self):
        r = self.client.get("/schema/")
        self.assertEqual(r.status_code, 200)
        paths = r.content.decode()
        for endpoint in ("/courses/", "/lessons/", "/subscriptions/", "/users/login/",
                         "/users/register/", "/users/payments/create/"):
            self.assertIn(endpoint, paths)

    def test_swagger_and_redoc_pages(self):
        self.assertEqual(self.client.get("/swagger/").status_code, 200)
        self.assertEqual(self.client.get("/redoc/").status_code, 200)


class StripePaymentTests(APITestCase):
    """Оплата курса через Stripe: запросы к API подменяются заглушками."""

    def setUp(self):
        from types import SimpleNamespace

        from materials.models import Course

        self.user = create_user("buyer@example.com")
        self.other = create_user("other@example.com")
        self.course = Course.objects.create(title="Python", owner=self.other)
        self.client.force_authenticate(self.user)
        self.session = SimpleNamespace(
            id="cs_test_123",
            url="https://checkout.stripe.com/pay/cs_test_123",
            status="open",
            payment_status="unpaid",
        )

    def mock_stripe(self, mock_product, mock_price, mock_session):
        from types import SimpleNamespace

        mock_product.return_value = SimpleNamespace(id="prod_123")
        mock_price.return_value = SimpleNamespace(id="price_123")
        mock_session.return_value = self.session

    from unittest.mock import patch

    @patch("users.services.stripe.checkout.Session.create")
    @patch("users.services.stripe.Price.create")
    @patch("users.services.stripe.Product.create")
    def test_create_payment(self, mock_product, mock_price, mock_session):
        self.mock_stripe(mock_product, mock_price, mock_session)
        r = self.client.post("/users/payments/create/", {"course": self.course.pk, "amount": "1990.00"})
        self.assertEqual(r.status_code, 201, r.json())
        self.assertEqual(r.json()["payment_link"], self.session.url)
        self.assertEqual(r.json()["stripe_session_id"], "cs_test_123")

        from users.models import Payment

        payment = Payment.objects.get(user=self.user, paid_course=self.course)
        # сумма ушла в Stripe в копейках (× 100)
        self.assertEqual(mock_price.call_args.kwargs["unit_amount"], 199000)
        self.assertEqual(mock_price.call_args.kwargs["currency"], "rub")
        self.assertEqual(mock_session.call_args.kwargs["line_items"], [{"price": "price_123", "quantity": 1}])
        self.assertEqual(payment.stripe_product_id, "prod_123")
        self.assertEqual(payment.stripe_price_id, "price_123")
        self.assertEqual(payment.payment_method, "stripe")
        self.assertEqual(payment.payment_status, "pending")

    @patch("users.services.stripe.checkout.Session.create")
    @patch("users.services.stripe.Price.create")
    @patch("users.services.stripe.Product.create")
    def test_stripe_error_returns_502_and_rolls_back(self, mock_product, mock_price, mock_session):
        from users import services

        mock_product.side_effect = services.StripeError("Stripe: карта отклонена")
        r = self.client.post("/users/payments/create/", {"course": self.course.pk, "amount": "100.00"})
        self.assertEqual(r.status_code, 502)
        self.assertIn("карта отклонена", str(r.json()))

        from users.models import Payment

        self.assertFalse(Payment.objects.exists())  # платёж не остался висеть без ссылки

    def test_validation(self):
        self.assertEqual(self.client.post("/users/payments/create/",
                                          {"course": self.course.pk, "amount": "0"}).status_code, 400)
        self.assertEqual(self.client.post("/users/payments/create/",
                                          {"course": 9999, "amount": "100"}).status_code, 400)
        self.assertEqual(self.client.post("/users/payments/create/",
                                          {"amount": "100"}).status_code, 400)

    @patch("users.services.stripe.checkout.Session.retrieve")
    def test_payment_status_sync(self, mock_retrieve):
        from types import SimpleNamespace

        from users.models import Payment

        payment = Payment.objects.create(
            user=self.user, paid_course=self.course, amount=100, payment_method="stripe",
            stripe_session_id="cs_test_123",
        )
        mock_retrieve.return_value = SimpleNamespace(status="complete", payment_status="paid")
        r = self.client.get(f"/users/payments/{payment.pk}/status/")
        self.assertEqual(r.status_code, 200, r.json())
        self.assertEqual(r.json()["payment_status"], "paid")
        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, "paid")
        self.assertEqual(mock_retrieve.call_args.kwargs["id"], "cs_test_123")

    @patch("users.services.stripe.checkout.Session.retrieve")
    def test_expired_session_status(self, mock_retrieve):
        from types import SimpleNamespace

        from users.models import Payment

        payment = Payment.objects.create(
            user=self.user, paid_course=self.course, amount=100, payment_method="stripe",
            stripe_session_id="cs_test_123",
        )
        mock_retrieve.return_value = SimpleNamespace(status="expired", payment_status="unpaid")
        r = self.client.get(f"/users/payments/{payment.pk}/status/")
        self.assertEqual(r.json()["payment_status"], "expired")

    def test_status_without_session_and_foreign_payment(self):
        from users.models import Payment

        cash_payment = Payment.objects.create(
            user=self.user, paid_course=self.course, amount=100, payment_method="cash",
        )
        self.assertEqual(self.client.get(f"/users/payments/{cash_payment.pk}/status/").status_code, 400)

        foreign = Payment.objects.create(
            user=self.other, paid_course=self.course, amount=100, payment_method="stripe",
            stripe_session_id="cs_test_999",
        )
        self.assertEqual(self.client.get(f"/users/payments/{foreign.pk}/status/").status_code, 404)

    def test_anonymous_cannot_pay(self):
        self.client.force_authenticate(user=None)
        r = self.client.post("/users/payments/create/", {"course": self.course.pk, "amount": "100"})
        self.assertEqual(r.status_code, 401)


class CeleryConfigTests(APITestCase):
    """Настройки Celery: таймзона совпадает с проектом, задача в расписании."""

    def test_celery_settings(self):
        from django.conf import settings

        self.assertEqual(settings.CELERY_TIMEZONE, settings.TIME_ZONE)
        self.assertIn("block_inactive_users", settings.CELERY_BEAT_SCHEDULE)
        entry = settings.CELERY_BEAT_SCHEDULE["block_inactive_users"]
        self.assertEqual(entry["task"], "users.tasks.block_inactive_users")
        self.assertTrue(settings.CELERY_BROKER_URL)

    def test_celery_app_loads_tasks(self):
        from config.celery import app

        self.assertIn("users.tasks.block_inactive_users", app.tasks)
        self.assertIn("materials.tasks.send_course_update_notification", app.tasks)


class BlockInactiveUsersTaskTests(APITestCase):
    """Периодическая задача: блокирует только неактивных больше месяца."""

    def test_blocks_only_inactive_users(self):
        from django.utils import timezone as tz

        from users.tasks import block_inactive_users

        old_user = create_user("old@example.com")
        User.objects.filter(pk=old_user.pk).update(last_login=tz.now() - timedelta(days=31))
        recent_user = create_user("recent@example.com")
        User.objects.filter(pk=recent_user.pk).update(last_login=tz.now() - timedelta(days=1))
        never_logged_in = create_user("never@example.com")  # last_login=None — не трогаем

        blocked = block_inactive_users()
        self.assertEqual(blocked, 1)

        old_user.refresh_from_db()
        recent_user.refresh_from_db()
        never_logged_in.refresh_from_db()
        self.assertFalse(old_user.is_active)
        self.assertTrue(recent_user.is_active)
        self.assertTrue(never_logged_in.is_active)

    def test_batch_update_single_query(self):
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        from django.utils import timezone as tz

        from users.tasks import block_inactive_users

        for i in range(3):
            user = create_user(f"old{i}@example.com")
            User.objects.filter(pk=user.pk).update(last_login=tz.now() - timedelta(days=40))

        with CaptureQueriesContext(connection) as ctx:
            block_inactive_users()
        updates = [q for q in ctx.captured_queries if q["sql"].startswith("UPDATE")]
        self.assertEqual(len(updates), 1)  # один запрос, а не по одному на пользователя
