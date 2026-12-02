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
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny, IsAuthenticated

from users.models import Payment, User
from users.permissions import IsSelf
from users.serializers import (
    PaymentSerializer,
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
        # Чужой профиль отдаём без фамилии и истории платежей.
        if self.request.method == "GET" and self.get_object() != self.request.user:
            return UserPublicSerializer
        if self.request.method == "GET":
            return UserProfileSerializer
        return UserSerializer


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
