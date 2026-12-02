"""
Кастомные права доступа проекта.

- IsModer — пользователь входит в группу «Модераторы»
  (группа назначается через админ-панель, фикстура — users/fixtures/groups.json).
- IsOwner — пользователь является владельцем объекта (поле owner).
- IsSelf — пользователь работает со своим профилем.

Права комбинируются операторами &, |, ~ — например, изменять курс могут
модераторы и владельцы: permission_classes = [IsAuthenticated, IsModer | IsOwner].
"""

from rest_framework.permissions import BasePermission


class IsModer(BasePermission):
    """Пользователь состоит в группе «Модераторы»."""

    message = "Это действие недоступно модераторам."

    def has_permission(self, request, view):
        return request.user.groups.filter(name="Модераторы").exists()

    def has_object_permission(self, request, view, obj):
        # Проверка на уровне объекта совпадает с проверкой на уровне запроса —
        # иначе отрицание ~IsModer запрещало бы объекты даже немодераторам.
        return self.has_permission(request, view)


class IsOwner(BasePermission):
    """Пользователь — владелец объекта (obj.owner)."""

    message = "Доступно только владельцу объекта."

    def has_object_permission(self, request, view, obj):
        return obj.owner == request.user


class IsSelf(BasePermission):
    """Пользователь работает со своим профилем."""

    message = "Изменять и удалять можно только свой профиль."

    def has_object_permission(self, request, view, obj):
        return obj == request.user
