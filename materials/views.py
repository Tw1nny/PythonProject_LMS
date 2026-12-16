"""
CRUD учебных материалов.

- Курсы — ViewSet (CourseViewSet): список, создание, просмотр,
  изменение и удаление через один класс и роутер.
- Уроки — Generic-классы: отдельный класс на каждое действие.

Права доступа (users/permissions.py):
- все эндпоинты требуют авторизации (IsAuthenticated задан в настройках);
- создавать и удалять курсы и уроки модераторам нельзя (~IsModer);
- изменять и просматривать чужие материалы могут модераторы (IsModer | IsOwner);
- обычный пользователь видит и меняет только свои курсы и уроки (IsOwner),
  в списках выборка ограничена его объектами (get_queryset).

При создании владельцем становится авторизованный пользователь (perform_create).
"""

from rest_framework import generics, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datetime import timedelta

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone

from drf_spectacular.utils import extend_schema

from materials.models import Course, Lesson, Subscription
from materials.paginators import MaterialsPagination
from materials.serializers import (
    CourseSerializer,
    LessonSerializer,
    SubscriptionRequestSerializer,
    SubscriptionResponseSerializer,
)
from materials.tasks import send_course_update_notification
from users.permissions import IsModer, IsOwner


class CourseViewSet(viewsets.ModelViewSet):
    serializer_class = CourseSerializer
    pagination_class = MaterialsPagination

    def get_queryset(self):
        # prefetch_related — уроки всех курсов и подписки текущего пользователя
        # загружаются отдельными запросами, без N+1
        user = self.request.user
        if not user.is_authenticated:
            return Course.objects.none()  # анонимы сюда не попадают; ветка для генерации схемы
        queryset = Course.objects.prefetch_related(
            "lessons",
            Prefetch(
                "subscriptions",
                queryset=Subscription.objects.filter(user=user),
                to_attr="user_subscriptions",
            ),
        )
        if user.groups.filter(name="Модераторы").exists():
            return queryset  # модератор видит все курсы
        return queryset.filter(owner=user)

    def get_permissions(self):
        if self.action == "create":
            self.permission_classes = [IsAuthenticated, ~IsModer]
        elif self.action == "destroy":
            self.permission_classes = [IsAuthenticated, ~IsModer, IsOwner]
        elif self.action in ("retrieve", "update", "partial_update"):
            self.permission_classes = [IsAuthenticated, IsModer | IsOwner]
        else:
            self.permission_classes = [IsAuthenticated]
        return [permission() for permission in self.permission_classes]

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def perform_update(self, serializer):
        # Уведомляем подписчиков, только если курс не обновлялся больше 4 часов,
        # и строго после успешного сохранения изменений.
        should_notify = timezone.now() - self.get_object().updated_at >= timedelta(hours=4)
        course = serializer.save()
        if should_notify:
            send_course_update_notification.delay(course.pk)


class LessonListAPIView(generics.ListAPIView):
    serializer_class = LessonSerializer
    pagination_class = MaterialsPagination

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Lesson.objects.none()  # анонимы сюда не попадают; ветка для генерации схемы
        queryset = Lesson.objects.all()
        if user.groups.filter(name="Модераторы").exists():
            return queryset  # модератор видит все уроки
        return queryset.filter(owner=user)


class LessonCreateAPIView(generics.CreateAPIView):
    serializer_class = LessonSerializer
    permission_classes = [IsAuthenticated, ~IsModer]  # модератор не создаёт уроки

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class LessonRetrieveAPIView(generics.RetrieveAPIView):
    queryset = Lesson.objects.all()
    serializer_class = LessonSerializer
    permission_classes = [IsAuthenticated, IsModer | IsOwner]


class LessonUpdateAPIView(generics.UpdateAPIView):
    queryset = Lesson.objects.all()
    serializer_class = LessonSerializer
    permission_classes = [IsAuthenticated, IsModer | IsOwner]


class LessonDestroyAPIView(generics.DestroyAPIView):
    queryset = Lesson.objects.all()
    serializer_class = LessonSerializer  # используется только для документации
    # удалять урок может только его владелец, модератору удаление запрещено
    permission_classes = [IsAuthenticated, ~IsModer, IsOwner]


class SubscriptionAPIView(APIView):
    """
    Управление подпиской текущего пользователя на курс (POST /subscriptions/).

    Тело запроса: {"course": <id>}. Если подписка есть — удаляется,
    если нет — создаётся. Ответ: {"message": "подписка добавлена|удалена"}.
    """

    @extend_schema(request=SubscriptionRequestSerializer, responses={200: SubscriptionResponseSerializer})
    def post(self, request, *args, **kwargs):
        serializer = SubscriptionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        course = get_object_or_404(Course, pk=serializer.validated_data["course"])
        subscription = Subscription.objects.filter(user=user, course=course)

        if subscription.exists():
            subscription.delete()
            message = "подписка удалена"
        else:
            Subscription.objects.create(user=user, course=course)
            message = "подписка добавлена"
        return Response({"message": message})
