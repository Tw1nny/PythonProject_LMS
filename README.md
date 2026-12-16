# LMS — бэкенд платформы онлайн-обучения

SPA-бэкенд на Django REST framework: сервер отдаёт клиенту JSON.
Пользователи могут размещать курсы и уроки. API закрыто JWT-авторизацией:
обычный пользователь работает только со своими материалами, модератор
видит и редактирует любые курсы и уроки, но не создаёт и не удаляет их.

## Стек

Python 3.13, Django 5.2, Django REST framework, Simple JWT, django-filter,
drf-spectacular, Stripe, Celery + Redis, PostgreSQL, Pillow.

## Фоновые задачи (Celery)

Брокер и бэкенд результатов — Redis, адреса в `.env`
(`CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`). Таймзона Celery совпадает
с таймзоной проекта (`Europe/Moscow`).

Запуск (после `runserver`, в отдельных терминалах):

```bash
celery -A config worker --loglevel=info --pool=solo   # Windows: пул solo
celery -A config beat --loglevel=info
```

Задачи:

- **`send_course_update_notification`** (`materials/tasks.py`) — письмо
  подписчикам курса о его обновлении. Вызывается из `CourseViewSet.perform_update`
  строго после сохранения и только если курс не обновлялся больше 4 часов
  (проверка по `updated_at` через `timezone.now()`).
- **`block_inactive_users`** (`users/tasks.py`) — периодическая задача
  celery-beat (ежедневно в полночь, `CELERY_BEAT_SCHEDULE`): блокирует
  (`is_active=False`) пользователей, не заходивших больше месяца
  (по `last_login`). Обновление выполняется одним запросом (batch).

По умолчанию письма печатаются в консоль; для реальной отправки заполните
блок «Почта» в `.env`.

## Документация API

Документация генерируется drf-spectacular и доступна после запуска сервера:

- Swagger UI — http://127.0.0.1:8000/swagger/
- ReDoc — http://127.0.0.1:8000/redoc/
- Схема OpenAPI — http://127.0.0.1:8000/schema/

## Оплата курсов через Stripe

`POST /users/payments/create/` с телом `{"course": <id>, "amount": "1990.00"}`
создаёт в Stripe продукт (по названию курса), цену (сумма × 100 — в копейках)
и Checkout-сессию, а в ответе возвращает платёж со ссылкой на оплату
(`payment_link`). Все id (`stripe_product_id`, `stripe_price_id`,
`stripe_session_id`) сохраняются в платеже.

`GET /users/payments/<id>/status/` запрашивает сессию в Stripe и обновляет
статус платежа (`pending` → `paid` / `unpaid` / `expired`). Статус можно
проверять только по своим платежам.

Для работы нужен тестовый ключ Stripe в `.env` (`STRIPE_SECRET_KEY`,
https://dashboard.stripe.com/test/apikeys). Оплата проверяется тестовыми
картами из документации Stripe (например, `4242 4242 4242 4242`).
Запросы к Stripe — в `users/services.py`.

## Структура

```
PythonProject_LMS/
├── config/          # настройки (DRF, JWT-авторизация в REST_FRAMEWORK), корневые URL
├── users/           # пользователь: вход по email, регистрация, профиль, платежи
│   ├── permissions.py  # IsModer, IsOwner, IsSelf
│   ├── services.py     # запросы к Stripe: продукт, цена, сессия, статус
│   └── fixtures/    # users.json, payments.json, groups.json (группа «Модераторы»)
├── materials/       # курсы и уроки: модели, сериализаторы, CRUD
│   ├── validators.py   # проверка ссылок: только youtube.com
│   ├── paginators.py   # пагинация списков курсов и уроков
│   └── fixtures/    # materials.json — курсы и уроки
├── docs/
│   └── LMS.postman_collection.json   # готовая коллекция запросов для Postman
├── requirements.txt
└── .env.example
```

## Модели

- **User** (`users`) — наследуется от `AbstractUser` (а он от `AbstractBaseUser`):
  все поля обычного пользователя, вход по email (`USERNAME_FIELD = "email"`),
  плюс телефон, город и аватарка.
- **Course** (`materials`) — название, превью (картинка), описание, владелец.
  В ответе курса есть признак `is_subscribed` — подписан ли текущий
  пользователь на обновления курса.
- **Lesson** (`materials`) — название, описание, превью (картинка), ссылка на видео
  (только youtube.com — проверяется валидатором `validate_youtube_url`),
  курс (`ForeignKey`: в одном курсе много уроков, при удалении курса удаляются
  и его уроки) и владелец.
- **Subscription** (`materials`) — подписка пользователя на обновления курса:
  пользователь + курс, пара уникальна (UniqueConstraint).
- **Payment** (`users`) — платёж: пользователь, дата оплаты, оплаченный курс
  или отдельно оплаченный урок (ссылки на модели), сумма, способ оплаты
  (наличные или перевод на счёт). В одном платеже — либо курс, либо урок.

## Установка и запуск

1. Установите зависимости: `pip install -r requirements.txt`
2. Скопируйте `.env.example` в `.env` и заполните `SECRET_KEY` и пароль PostgreSQL.
3. Создайте базу и примените миграции:

   ```bash
   psql -U postgres -c "CREATE DATABASE lms_db;"
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver
   ```

4. Заполните базу тестовыми данными из фикстур — группа «Модераторы»,
   3 пользователя, 2 курса, 5 уроков и 8 платежей:

   ```bash
   python manage.py loaddata groups users materials payments
   ```

   У тестовых данных номера начинаются со 101, поэтому они не затирают то, что
   вы создали сами. Пароль тестовых пользователей — `Str0ng-Pass-2026`.

## Авторизация (JWT)

Все эндпоинты, кроме регистрации и получения токенов, требуют заголовок
`Authorization: Bearer <access-токен>`.

| Метод | Адрес | Действие |
|---|---|---|
| POST | `/users/register/` | регистрация (email + пароль), доступна без авторизации |
| POST | `/users/login/` | вход: возвращает пару `access` / `refresh` |
| POST | `/users/token/refresh/` | обновление access-токена по refresh-токену |

Время жизни токенов: access — 60 минут, refresh — 1 день
(`SIMPLE_JWT` в `config/settings.py`).

## Права доступа

Права — классы в `users/permissions.py`: `IsModer` (группа «Модераторы»),
`IsOwner` (владелец объекта), `IsSelf` (свой профиль). Группа назначается
пользователю через админ-панель.

| Действие | Пользователь | Модератор |
|---|---|---|
| Свои курсы и уроки: создание, просмотр, изменение, удаление | да | да |
| Просмотр и изменение чужих курсов и уроков | нет | да |
| Создание и удаление курсов и уроков | да (своих) | нет (403) |
| Просмотр любого профиля | да (общая информация) | да |
| Редактирование и удаление профиля | только свой | только свой |

Владелец проставляется автоматически при создании курса или урока
(`perform_create`). Чужой профиль отдаётся без фамилии и истории платежей.

## Эндпоинты

### Курсы — ViewSet (`CourseViewSet`)

| Метод | Адрес | Действие |
|---|---|---|
| GET | `/courses/` | список курсов (пагинация) |
| POST | `/courses/` | создать курс |
| GET | `/courses/<id>/` | курс с уроками (`lessons_count`, `lessons`) и признаком подписки (`is_subscribed`) |
| PUT / PATCH | `/courses/<id>/` | изменить курс |
| DELETE | `/courses/<id>/` | удалить курс |

### Уроки — Generic-классы

| Метод | Адрес | Класс |
|---|---|---|
| GET | `/lessons/` | `LessonListAPIView` (пагинация) |
| POST | `/lessons/create/` | `LessonCreateAPIView` |
| GET | `/lessons/<id>/` | `LessonRetrieveAPIView` |
| PUT / PATCH | `/lessons/<id>/update/` | `LessonUpdateAPIView` |
| DELETE | `/lessons/<id>/delete/` | `LessonDestroyAPIView` |

Поле `video_url` урока принимает только ссылки на youtube.com
(валидатор `validate_youtube_url` в `materials/validators.py`).

Списки курсов и уроков выводятся постранично: по умолчанию 10 элементов,
размер страницы меняется параметром `?page_size=` (максимум 50),
страница — `?page=` (`materials/paginators.py` → `MaterialsPagination`).

### Подписка на курс (`SubscriptionAPIView`)

| Метод | Адрес | Действие |
|---|---|---|
| POST | `/subscriptions/` | `{"course": <id>}` — если подписки нет, создаётся; если есть — удаляется. Ответ: `{"message": "подписка добавлена"}` или `{"message": "подписка удалена"}` |

### Профиль пользователя — Generic-классы

| Метод | Адрес | Действие |
|---|---|---|
| GET | `/users/` | список пользователей |
| GET | `/users/<id>/` | профиль: свой — с историей платежей (`payments`), чужой — только общая информация |
| PUT / PATCH | `/users/<id>/` | редактирование своего профиля |
| DELETE | `/users/<id>/` | удаление своего профиля |

Пароль и права пользователя через этот эндпоинт не меняются.

### Оплата через Stripe

| Метод | Адрес | Действие |
|---|---|---|
| POST | `/users/payments/create/` | оплатить курс: `{"course": <id>, "amount": "1990.00"}` → платёж со ссылкой на оплату |
| GET | `/users/payments/<id>/status/` | проверить статус платежа в Stripe и обновить его в базе |

### Платежи — список с фильтрацией (`PaymentListAPIView`)

`GET /users/payments/` — параметры можно сочетать:

| Параметр | Пример | Что делает |
|---|---|---|
| `ordering` | `?ordering=payment_date` / `?ordering=-payment_date` | сортировка по дате оплаты по возрастанию / убыванию (по умолчанию — сначала новые) |
| `paid_course` | `?paid_course=101` | платежи за курс |
| `paid_lesson` | `?paid_lesson=104` | платежи за урок |
| `payment_method` | `?payment_method=cash` / `transfer` | наличные / перевод на счёт |

## Проверка в Postman

Импортируйте `docs/LMS.postman_collection.json` (File → Import). В коллекции
38 запросов по всем эндпоинтам; адрес сервера задаётся переменной `base_url`
(по умолчанию `http://127.0.0.1:8000`).

Сначала выполните запрос «Вход» из папки «Авторизация (JWT)» — токен
сохранится в переменную `access_token` и подставится в остальные запросы
автоматически (Bearer-авторизация настроена на уровне коллекции). Чтобы
загрузить превью, откройте запрос «Создать курс с превью (form-data)»
и выберите файл в поле `preview`.

## Тесты

```bash
python manage.py test
```

76 тестов: модель пользователя, регистрация, JWT, профиль свой/чужой,
CRUD курсов и уроков, валидация ссылок на видео, подписка, пагинация,
права анонима, владельца и модератора, платежи и фикстуры, документация
API, оплата через Stripe (запросы к Stripe подменяются заглушками),
задачи Celery: рассылка подписчикам (вызов после обновления, порог 4 часа),
блокировка неактивных пользователей (batch, расписание beat).

Покрытие измеряется coverage, отчёт — в `coverage.txt`:

```bash
coverage run --source=materials,users,config manage.py test
coverage report > coverage.txt
```

## Соответствие критериям

| Критерий | Где реализовано |
|---|---|
| DRF подключён | `config/settings.py` → `INSTALLED_APPS`, `REST_FRAMEWORK` |
| Пользователь: `AbstractBaseUser` (через `AbstractUser`), `USERNAME_FIELD = "email"`, телефон, город, аватарка | `users/models.py` |
| Модель курса | `materials/models.py` → `Course` |
| Модель урока со связью с курсом | `materials/models.py` → `Lesson.course` |
| CRUD курса на ViewSet | `materials/views.py` → `CourseViewSet`, роутер в `materials/urls.py` |
| CRUD урока на Generic-классах | `materials/views.py` → `Lesson*APIView` |
| Доп.: редактирование профиля | `users/views.py` → `UserProfileAPIView` |
| Количество уроков курса — `SerializerMethodField` | `materials/serializers.py` → `CourseSerializer.get_lessons_count` |
| Модель платежей | `users/models.py` → `Payment` |
| Данные платежей через фикстуры | `users/fixtures/payments.json` (+ `users.json`, `materials/fixtures/materials.json`) |
| Уроки курса через сериализатор связанной модели | `CourseSerializer.lessons = LessonSerializer(many=True)` |
| Сортировка платежей по дате, фильтры по курсу, уроку, способу оплаты | `users/views.py` → `PaymentListAPIView` (`DjangoFilterBackend`, `OrderingFilter`) |
| Доп.: история платежей в профиле | `users/serializers.py` → `PaymentHistorySerializer`, `UserProfileSerializer` |
| JWT-авторизация, все эндпоинты закрыты | `config/settings.py` → `REST_FRAMEWORK`, `SIMPLE_JWT` |
| Регистрация с проверкой существующего пользователя | `users/serializers.py` → `RegisterSerializer`, `users/views.py` → `UserCreateAPIView` |
| Получение пары access/refresh | `users/urls.py` → `login/`, `token/refresh/` |
| Открытые эндпоинты: регистрация и токены | `AllowAny` в `UserCreateAPIView` и `users/urls.py` |
| CRUD пользователей (получение, обновление, удаление) | `users/views.py` → `UserListAPIView`, `UserProfileAPIView` (RetrieveUpdateDestroy) |
| Группа модераторов и фикстура | `users/fixtures/groups.json` (группа «Модераторы») |
| Модератор не создаёт и не удаляет курсы/уроки | `materials/views.py` → `~IsModer` в `get_permissions()` и `permission_classes` |
| Свои разрешения для каждого action | `CourseViewSet.get_permissions()`, `permission_classes` уроков |
| Поле владельца в курсе и уроке | `materials/models.py` → `owner` (ForeignKey на пользователя) |
| Владелец заполняется авторизованным пользователем | `perform_create()` в `CourseViewSet` и `LessonCreateAPIView` |
| Работа только со своими объектами | `users/permissions.py` → `IsOwner`, фильтрация в `get_queryset()` |
| Доп.: чужой профиль без фамилии и платежей | `users/serializers.py` → `UserPublicSerializer`, `users/views.py` → `UserProfileAPIView.get_serializer_class()` |
| Валидация ссылок: только youtube.com | `materials/validators.py` → `validate_youtube_url`, подключён к полю `video_url` в `LessonSerializer` |
| Модель подписки, уникальность пары пользователь+курс | `materials/models.py` → `Subscription` (`UniqueConstraint`) |
| Эндпоинт подписки: создание/удаление с сообщением | `materials/views.py` → `SubscriptionAPIView`, маршрут `subscriptions/` |
| Признак подписки в данных курса | `materials/serializers.py` → `CourseSerializer.get_is_subscribed` |
| Пагинация курсов и уроков | `materials/paginators.py` → `MaterialsPagination` (`page_size`, `page_size_query_param`, `max_page_size`), `pagination_class` в контроллерах |
| Тесты CRUD уроков, подписки, доступов всех групп | `materials/tests.py`, `users/tests.py` (`force_authenticate`) |
| Отчёт о покрытии | `coverage.txt` |
| Документация API | drf-spectacular: `config/urls.py` → `/swagger/`, `/redoc/`, `/schema/`; ручные описания — `@extend_schema` в `SubscriptionAPIView`, `PaymentStatusAPIView` |
| Оплата курса через Stripe | `users/services.py` (продукт → цена в копейках → сессия), `users/views.py` → `PaymentCreateAPIView` |
| ID и ссылка сохранены в платеже | `users/models.py` → `stripe_product_id`, `stripe_price_id`, `stripe_session_id`, `payment_link` |
| Доп.: статус платежа из Stripe | `users/views.py` → `PaymentStatusAPIView`, `users/services.py` → `retrieve_session` |
| Инстанс Celery | `config/celery.py`, `config/__init__.py` |
| Redis вынесен в .env | `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` в `.env` → `config/settings.py` |
| Рассылка подписчикам при обновлении курса | `materials/tasks.py` → `send_course_update_notification`, вызов `.delay()` в `CourseViewSet.perform_update` |
| Доп.: уведомление только если курс не обновлялся > 4 часов | `Course.updated_at` + проверка `timezone.now()` в `perform_update` |
| Блокировка неактивных (> месяца) пользователей по расписанию | `users/tasks.py` → `block_inactive_users` (batch `update()`), `CELERY_BEAT_SCHEDULE` в `config/settings.py` |
| Таймзона Celery = таймзоне проекта | `CELERY_TIMEZONE = TIME_ZONE` в `config/settings.py` |
