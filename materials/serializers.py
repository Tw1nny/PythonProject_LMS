from rest_framework import serializers

from materials.models import Course, Lesson


class LessonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lesson
        fields = "__all__"
        read_only_fields = ("owner",)


class CourseSerializer(serializers.ModelSerializer):
    """Курс вместе с количеством уроков и списком самих уроков."""

    lessons_count = serializers.SerializerMethodField()
    lessons = LessonSerializer(many=True, read_only=True)

    class Meta:
        model = Course
        fields = ("id", "title", "preview", "description", "owner", "lessons_count", "lessons")
        read_only_fields = ("owner",)

    def get_lessons_count(self, course):
        return course.lessons.count()
