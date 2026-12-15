"""
Сервисные функции для работы со Stripe (оплата курсов).

Поток: создание продукта → создание цены (сумма в копейках, то есть
рубли × 100) → создание Checkout-сессии, которая возвращает ссылку
на оплату. Ошибки Stripe превращаются в StripeError с понятным текстом.
Дополнительно — получение сессии по id для проверки статуса платежа.
"""

import stripe
from django.conf import settings

stripe.api_key = settings.STRIPE_SECRET_KEY


class StripeError(Exception):
    """Не удалось выполнить запрос к Stripe."""


def _call(action, **kwargs):
    """Вызывает метод Stripe API и переводит его ошибки в StripeError."""
    try:
        return action(**kwargs)
    except stripe.error.StripeError as exc:
        message = getattr(exc, "user_message", None) or str(exc)
        raise StripeError(f"Stripe: {message}") from exc


def create_product(name):
    """Создаёт продукт в Stripe (например, по названию курса)."""
    return _call(stripe.Product.create, name=name)


def create_price(product_id, amount):
    """Создаёт цену продукта. Сумма передаётся в копейках: рубли × 100."""
    return _call(
        stripe.Price.create,
        product=product_id,
        unit_amount=int(amount * 100),
        currency="rub",
    )


def create_checkout_session(price_id):
    """Создаёт Checkout-сессию по id цены; в ответе — ссылка на оплату (session.url)."""
    return _call(
        stripe.checkout.Session.create,
        mode="payment",
        line_items=[{"price": price_id, "quantity": 1}],
        success_url=settings.STRIPE_SUCCESS_URL,
        cancel_url=settings.STRIPE_CANCEL_URL,
    )


def retrieve_session(session_id):
    """Возвращает Checkout-сессию по id — для проверки статуса платежа."""
    return _call(stripe.checkout.Session.retrieve, id=session_id)
