# Пакет food_tracker

Это исполняемый backend приложения. Начать чтение удобно с [main.py](main.py):
`create_app` собирает FastAPI из настроек, адаптеров, инфраструктуры и трёх роутеров.
Uvicorn использует объект `food_tracker.main:app`.

| Папка | Что в ней | Когда открывать |
|---|---|---|
| [application](application/README.md) | Жизненный цикл, middleware, обработчики ошибок | Как запускается API и обрабатывается запрос |
| [api](api/README.md) | Системный health endpoint и общая DTO | Готовность сервиса и формат JSON |
| [core](core/README.md) | Настройки, время, ошибки, операции авторизации, локальная setup-утилита | Откуда берутся параметры и общие механизмы |
| [db](db/README.md) | ORM-основа, engine и сессия запроса | Подключение к PostgreSQL |
| [modules](modules/README.md) | Предметные модули auth и users | Регистрация, вход и профиль |

`api` не является каталогом всех HTTP-ручек. Полный набор подключён в `main.py`:
`api.health.router`, `modules.auth.router`, `modules.users.router`.

`__init__.py` описывает Python-пакет; точка запуска сервиса находится в `main.py`.
[На уровень выше](../README.md).
