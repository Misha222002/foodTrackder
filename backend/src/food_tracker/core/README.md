# Общие механизмы и конфигурация

| Файл | Что делает | Основные потребители |
|---|---|---|
| [config.py](config.py) | Читает/проверяет серверные Settings | main, engine, AuthService, SMTP и локальные команды |
| [clock.py](clock.py) | UTC-время и тип подменяемых часов | main, сервисы, worker, тесты |
| [errors.py](errors.py) | DomainError и публичный ApiError | Сервисы, зависимости и HTTP-обработчики ошибок |
| [security.py](security.py) | Argon2id, JWT, HMAC, CSRF | AuthService, auth-зависимости/контроллер и почтовый адаптер |

## Как читать config.py

`.env` — текстовый файл установки сервера: адрес БД, параметры нашего почтового ящика,
секретные ключи и сроки. `Settings()` превращает строки в объект с типами и значениями
по умолчанию. Явные аргументы имеют приоритет над окружением процесса, окружение — над
`.env`, затем берутся значения по умолчанию. Для тестов можно передать отдельный URL БД
или выключить worker. Приём пользовательской формы этот класс не выполняет.

Например, `FOOD_TRACKER_SMTP_PORT=465` превращается в `settings.smtp_port`, целое число.
SMTP-адаптер использует этот порт. `FOOD_TRACKER_ACCESS_JWT_SECRET` — ключ нашего сервера
для подписи токенов, он не является паролем посетителя сайта.

В `main.create_app` объект сохраняется как `app.state.settings`. Engine читает URL БД,
AuthService — TTL/лимиты/ключи, SmtpMailer — адрес сервера и данные отправителя.
Изменение `.env` не меняет уже созданный объект: после редактирования нужен перезапуск.
Сам `config.py` файл не записывает и переменные окружения не изменяет.

`validate_auth_keys` при создании Settings проверяет заданные серверные ключи:
минимальную длину/различие и формат ключа шифрования outbox. Это ловит ошибку настройки,
например случайно скопированный один ключ в несколько полей. Проверка не доказывает
случайность секрета. Отсутствие ключей допускается для health/экспорта; AuthService
дополнительно требует их наличие. Проверка токена посетителя находится в AuthService.

`validate_smtp_transport` проверяет согласованность установки почты: один способ TLS,
шифрование внешнего соединения, логин и пароль вместе. Это параметры нашего отправителя,
они не приходят в регистрации пользователя. Проверка не устанавливает SMTP-соединение.
Пригодность пароля проверяет SMTP-сервер при входе, получение письма — отдельная проверка.

[Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
описывает загрузку конфигурации из окружения и `.env`. Правила ключей/SMTP сверху —
собственные правила этого проекта. DTO проверяют поля запроса, AuthService — аккаунт,
пароль, код и состояние сеанса; тесты проверяют работу этих механизмов на примерах.

## Граница с application

`core` предоставляет настройки, часы, типы ошибок и вызываемые функции. Они сами не
регистрируют HTTP-маршруты и не запускают жизненный цикл FastAPI. `application` собирает
работу именно веб-приложения: middleware, обработчики ошибок, запуск/остановку ресурсов.
Например, core/config описывает и читает параметры подключения, а application/lifespan
использует эти параметры, чтобы открыть и закрыть ресурсы.
Это соглашение проекта, не особое требование Python; `core` здесь не означает чистое
предметное ядро. security по текущему использованию обслуживает авторизацию.

## Где вызываются валидаторы Settings

Вызовов `validate_auth_keys()` в контроллерах нет. Декораторы регистрируют методы в
Pydantic: при создании `Settings()` сначала проверяется поле database_url через
require_async_driver, затем вся модель через validate_auth_keys/validate_smtp_transport.
`mode="after"` означает, что поля уже преобразованы в типы Python. Порядок model-validator
соответствует их определению; при ошибке создание Settings завершается ValidationError.
Если передать готовый объект в create_app(settings), повторного Settings() там не будет.

| Создание Settings | Почему запускаются проверки |
|---|---|
| [main.create_app](../main.py) | `config = settings or Settings()` читает реальную установку API |
| [migrations.env.configure/migrate](../../../migrations/env.py) | Alembic получает URL выбранной БД |
| [scripts/check_smtp.main](../../../scripts/check_smtp.py) | Команда читает настройки отправителя перед соединением |
| [tests](../../../tests/README.md) | Fixtures создают Settings с отдельными тестовыми аргументами |

## Настройки Mail.ru

SMTP-параметры теперь редактируются вручную в игнорируемом backend/.env. Подключение
проверяется `scripts/check_smtp.py`, который не меняет файлы. Утилита записи .env и её
setup-скрипт удалены; HTTP-ручки изменения настроек не существует. Генератор начальных
ключей setup_local_auth остаётся отдельной локальной командой первой установки.

## Кто проверяет доступ

`security.py` содержит функции, вызываемые явно, а не общую автоматическую проверку.
Защищённый endpoint подключает `CurrentUser` из auth/dependencies.py. Эта зависимость
вызывает `AuthService.current_user`: проверка JWT, пользователя и активного сеанса в БД.
Health/register/login публичные; auth POST отдельно подключают Origin/CSRF. Для будущих
продуктов и рецептов доступ к конкретному объекту проверяет соответствующий сервис.
У каждой функции security.py описаны её потребители, параметры и результат.

[На уровень выше](../README.md).

## Конкретные вызовы security.py

| Функция | Прямые потребители |
|---|---|
| secret | [AuthService.__init__/account_key/transaction/limit](../modules/auth/service.py), функции security; [SmtpMailer._connection, enqueue, deliver_pending](../modules/auth/mail.py) |
| hash_password | [AuthService.register, reset_password](../modules/auth/service.py) |
| verify_password | [AuthService.register, login](../modules/auth/service.py) |
| digest | [AuthService.issue_tokens, refresh, logout](../modules/auth/service.py) |
| keyed_digest | [AuthService.account_key, transaction, limit](../modules/auth/service.py); code_digest/create_csrf/valid_csrf в security.py |
| code_digest | [AuthService.set_code, check_code](../modules/auth/service.py) |
| encode_token | [AuthService.issue_tokens](../modules/auth/service.py) — отдельно access и refresh |
| decode_token | [AuthService.current_user, session_claims, refresh](../modules/auth/service.py); logout использует session_claims |
| create_csrf | [auth.router.csrf](../modules/auth/router.py) |
| valid_csrf | [auth.router.csrf](../modules/auth/router.py) и [auth.dependencies.require_csrf](../modules/auth/dependencies.py) |

Каждая ссылка ведёт в вызывающий модуль; имя функции/метода указывает конкретное место.
Эти вызовы не являются скрытой общей проверкой всех endpoints.
