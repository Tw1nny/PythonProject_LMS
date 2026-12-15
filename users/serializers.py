from rest_framework import serializers

from materials.models import Course, Lesson
from users.models import Payment, User


class PaymentSerializer(serializers.ModelSerializer):
    """Платёж для списка платежей: курс и урок — по id."""

    class Meta:
        model = Payment
        fields = "__all__"

    def validate(self, attrs):
        course = attrs.get("paid_course", getattr(self.instance, "paid_course", None))
        lesson = attrs.get("paid_lesson", getattr(self.instance, "paid_lesson", None))
        if bool(course) == bool(lesson):
            raise serializers.ValidationError("Укажите либо оплаченный курс, либо отдельно оплаченный урок.")
        return attrs


class CourseShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = ("id", "title")


class LessonShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lesson
        fields = ("id", "title", "course")


class PaymentHistorySerializer(PaymentSerializer):
    """Расширенный сериализатор платежа для истории в профиле:
    вместо id — вложенные данные о курсе или уроке и название способа оплаты."""

    paid_course = CourseShortSerializer(read_only=True)
    paid_lesson = LessonShortSerializer(read_only=True)
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)

    class Meta(PaymentSerializer.Meta):
        fields = (
            "id",
            "payment_date",
            "amount",
            "payment_method",
            "payment_method_display",
            "paid_course",
            "paid_lesson",
        )


class RegisterSerializer(serializers.ModelSerializer):
    """Регистрация: email (уникальность проверяется), пароль хешируется при создании."""

    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ("id", "email", "password", "first_name", "last_name", "phone", "city", "avatar")
        read_only_fields = ("id",)

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    """Профиль пользователя. Пароль и служебные поля прав не выводятся и не меняются."""

    class Meta:
        model = User
        fields = ("id", "email", "first_name", "last_name", "phone", "city", "avatar", "date_joined")
        read_only_fields = ("id", "date_joined")


class UserPublicSerializer(serializers.ModelSerializer):
    """Чужой профиль: только общая информация — без фамилии и истории платежей."""

    class Meta:
        model = User
        fields = ("id", "email", "first_name", "phone", "city", "avatar")
        read_only_fields = fields


class UserProfileSerializer(UserSerializer):
    """Профиль вместе с историей платежей пользователя."""

    payments = PaymentHistorySerializer(many=True, read_only=True)

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ("payments",)


class PaymentCreateSerializer(serializers.ModelSerializer):
    """Создание платежа за курс через Stripe: курс и сумма в рублях.

    В ответе — платёж со ссылкой на оплату и id сессии Stripe."""

    course = serializers.PrimaryKeyRelatedField(
        queryset=Course.objects.all(), source="paid_course", label="Курс"
    )

    class Meta:
        model = Payment
        fields = ("id", "course", "amount", "payment_link", "stripe_session_id", "payment_status")
        read_only_fields = ("id", "payment_link", "stripe_session_id", "payment_status")

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Сумма оплаты должна быть больше нуля.")
        return value


class PaymentStatusSerializer(serializers.Serializer):
    """Статус платежа, полученный из Stripe."""

    payment_status = serializers.CharField()
