from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from users.views import (
    PaymentCreateAPIView,
    PaymentListAPIView,
    PaymentStatusAPIView,
    UserCreateAPIView,
    UserListAPIView,
    UserProfileAPIView,
)

app_name = "users"

urlpatterns = [
    path("register/", UserCreateAPIView.as_view(), name="register"),
    # Получение пары access/refresh и обновление access-токена — без авторизации
    path("login/", TokenObtainPairView.as_view(permission_classes=[AllowAny]), name="login"),
    path("token/refresh/", TokenRefreshView.as_view(permission_classes=[AllowAny]), name="token_refresh"),
    path("", UserListAPIView.as_view(), name="user_list"),
    path("payments/", PaymentListAPIView.as_view(), name="payment_list"),
    path("payments/create/", PaymentCreateAPIView.as_view(), name="payment_create"),
    path("payments/<int:pk>/status/", PaymentStatusAPIView.as_view(), name="payment_status"),
    path("<int:pk>/", UserProfileAPIView.as_view(), name="user_profile"),
]
