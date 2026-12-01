# Системный API и общие DTO

Папка содержит HTTP-части, общие для приложения, без отдельного предметного сценария.
Она не является списком всех ручек backend.

| Файл | Назначение и подключение |
|---|---|
| [health.py](health.py) | `GET /api/v1/health`: SELECT 1 в БД; `main.create_app` подключает как health_router |
| [schemas.py](schemas.py) | Общая ApiModel: camelCase в JSON и запрет лишних полей; используют DTO auth/users |

Регистрация, вход, коды и восстановление находятся в
[modules/auth/router.py](../modules/auth/router.py), профиль — в
[modules/users/router.py](../modules/users/router.py). Так контроллер лежит рядом со
схемами, сервисом и моделями своего предметного модуля. Все три роутера подключены в
[main.py](../main.py), поэтому попадают в единый OpenAPI и `/docs`.

[Официальный пример FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/)
показывает отдельные роутеры и их сборку через `include_router`; разделение по нашим
предметным модулям — выбранное соглашение проекта, не требование к имени папки.
[На уровень выше](../README.md).
