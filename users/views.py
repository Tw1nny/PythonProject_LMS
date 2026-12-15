"""
Контроллеры приложения users (Generic-классы):
- UserCreateAPIView: регистрация (POST /users/register/), доступна без авторизации;
- UserListAPIView: список пользователей (GET /users/);
- UserProfileAPIView: профиль пользователя (GET, PUT, PATCH, DELETE /users/<id>/).
  Свой профиль отдаётся с историей платежей, чужой — только общая информация
  (без фамилии и платежей). Изменять и удалять можно только свой профиль;
- PaymentListAPIView: список платежей с фильтрацией и сортировкой
  (GET /users/payments/).

Авторизация — JWT (по умолчанию IsAuthenticated задан в настройках проекта);
открыты только регистрация и эндпоинты токенов (users/urls.py).
"""

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.exceptions import APIException
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users import services
from users.models import Payment, User
from users.permissions import IsSelf
from users.serializers import (
    PaymentCreateSerializer,
    PaymentSerializer,
    PaymentStatusSerializer,
    RegisterSerializer,
    UserProfileSerializer,
    UserPublicSerializer,
    UserSerializer,
)


class UserCreateAPIView(generics.CreateAPIView):
    """Регистрация пользователя. Открыта всем, пароль хешируется в сериализаторе."""

    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class UserListAPIView(generics.ListAPIView):
    queryset = User.objects.all()
    serializer_class = UserSerializer


class UserProfileAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = User.objects.prefetch_related(
        Prefetch("payments", queryset=Payment.objects.select_related("paid_course", "paid_lesson"))
    )

    def get_permissions(self):
        # Просматривать профиль может любой авторизованный,
        # изменять и удалять — только владелец профиля.
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsAuthenticated(), IsSelf()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.request.method in ("PUT", "PATCH"):
            return UserSerializer
        # При генерации схемы документации объекта в URL нет — возвращаем полный сериализатор
        if not self.kwargs.get("pk"):
            return UserProfileSerializer
        # Чужой профиль отдаём без фамилии и истории платежей.
        if self.get_object() != self.request.user:
            return UserPublicSerializer
        return UserProfileSerializer


class PaymentListAPIView(generics.ListAPIView):
    """
    Список платежей.

    - сортировка по дате оплаты: ?ordering=payment_date (по возрастанию)
      или ?ordering=-payment_date (по убыванию, по умолчанию);
    - фильтр по курсу: ?paid_course=<id>;
    - фильтр по уроку: ?paid_lesson=<id>;
    - фильтр по способу оплаты: ?payment_method=cash или ?payment_method=transfer.
    Параметры можно сочетать.
    """

    queryset = Payment.objects.select_related("user", "paid_course", "paid_lesson")
    serializer_class = PaymentSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ("paid_course", "paid_lesson", "payment_method")
    ordering_fields = ("payment_date",)
    ordering = ("-payment_date",)


class StripeUnavailable(APIException):
    status_code = 502
    default_detail = "Платёжный сервис недоступен, попробуйте позже."


class PaymentCreateAPIView(generics.CreateAPIView):
    """
    Оплата курса через Stripe (POST /users/payments/create/).

    Тело: {"course": <id>, "amount": "1990.00"} — сумма в рублях.
    В Stripe создаются продукт (по названию курса), цена (сумма × 100 —
    в копейках) и Checkout-сессия; в платёж сохраняются их id и ссылка
    на оплату, которая возвращается в ответе.
    """

    serializer_class = PaymentCreateSerializer

    def perform_create(self, serializer):
        payment = serializer.save(user=self.request.user, payment_method=Payment.PaymentMethod.STRIPE)
        try:
            product = services.create_product(payment.paid_course.title)
            price = services.create_price(product.id, payment.amount)
            session = services.create_checkout_session(price.id)
        except services.StripeError as exc:
            payment.delete()  # не оставляем платёж без ссылки на оплату
            raise StripeUnavailable(str(exc)) from exc

        payment.stripe_product_id = product.id
        payment.stripe_price_id = price.id
        payment.stripe_session_id = session.id
        payment.payment_link = session.url
        payment.save(update_fields=["stripe_product_id", "stripe_price_id", "stripe_session_id", "payment_link"])


class PaymentStatusAPIView(APIView):
    """
    Статус платежа (GET /users/payments/<id>/status/).

    Запрашивает Checkout-сессию в Stripe по сохранённому id,
    обновляет статус платежа в базе и возвращает его.
    """

    @extend_schema(responses={200: PaymentStatusSerializer})
    def get(self, request, pk):
        payment = get_object_or_404(Payment, pk=pk, user=request.user)
        if not payment.stripe_session_id:
            return Response(
                {"detail": "У этого платежа нет сессии Stripe — оплата не через Stripe."},
                status=400,
            )
        try:
            session = services.retrieve_session(payment.stripe_session_id)
        except services.StripeError as exc:
            raise StripeUnavailable(str(exc)) from exc

        # status="expired" означает, что время сессии вышло; иначе смотрим payment_status
        payment.payment_status = (
            Payment.PaymentStatus.EXPIRED if session.status == "expired" else session.payment_status
        )
        payment.save(update_fields=["payment_status"])
        return Response({"payment_status": payment.payment_status})
