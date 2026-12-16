from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from materials.models import Course, Lesson
from materials.validators import validate_youtube_url


class LessonSerializer(serializers.ModelSerializer):
    # Ссылки на видео — только youtube.com
    video_url = serializers.URLField(required=False, allow_blank=True, validators=[validate_youtube_url])

    class Meta:
        model = Lesson
        fields = "__all__"
        read_only_fields = ("owner",)


class CourseSerializer(serializers.ModelSerializer):
    """Курс с количеством уроков, списком уроков и признаком подписки текущего пользователя."""

    lessons_count = serializers.SerializerMethodField()
    lessons = LessonSerializer(many=True, read_only=True)
    is_subscribed = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = ("id", "title", "preview", "description", "owner", "updated_at",
                  "lessons_count", "lessons", "is_subscribed")
        read_only_fields = ("owner", "updated_at")

    @extend_schema_field(serializers.IntegerField)
    def get_lessons_count(self, course):
        return course.lessons.count()

    @extend_schema_field(serializers.BooleanField)
    def get_is_subscribed(self, course):
        # При выборке через CourseViewSet подписки пользователя уже
        # загружены prefetch'ем (to_attr="user_subscriptions") — без лишних запросов.
        subscriptions = getattr(course, "user_subscriptions", None)
        if subscriptions is not None:
            return bool(subscriptions)
        user = self.context["request"].user
        if not user.is_authenticated:
            return False
        return course.subscriptions.filter(user=user).exists()


class SubscriptionRequestSerializer(serializers.Serializer):
    """Тело запроса на переключение подписки: id курса."""

    course = serializers.IntegerField(label="Курс")


class SubscriptionResponseSerializer(serializers.Serializer):
    """Ответ переключателя подписки: «подписка добавлена» или «подписка удалена»."""

    message = serializers.CharField()
