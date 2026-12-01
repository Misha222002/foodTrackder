"""Точка сборки FastAPI: соединить настройки, инфраструктуру и все группы ручек.

create_app вызывает регистрацию middleware/ошибок, передаёт lifespan в FastAPI и подключает
api.health, modules.auth.router и modules.users.router через include_router.
Uvicorn использует объект app; тесты и экспорт OpenAPI могут создать отдельное приложение.
"""

from fastapi import FastAPI

from food_tracker.api.health import router as health_router
from food_tracker.application.error_handlers import register_error_handlers
from food_tracker.application.lifespan import lifespan
from food_tracker.application.middleware import register_middleware
from food_tracker.core.clock import utc_now
from food_tracker.core.config import Settings
from food_tracker.modules.auth.mail import SmtpMailer
from food_tracker.modules.auth.router import router as auth_router
from food_tracker.modules.users.router import router as users_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Собрать экземпляр API с настройками, адаптерами, инфраструктурой и роутерами.

    Используется: объект main.app, тесты и scripts/export_openapi.py.
    Параметры: settings — готовый Settings для теста/переопределения либо None для чтения
    окружения/.env.
    Возвращает FastAPI. Settings() автоматически запускает валидаторы Pydantic; ресурсы
    открываются позже в lifespan.
    """
    config = settings or Settings()
    app = FastAPI(title="Ем по плану API", version="0.1.0", lifespan=lifespan)
    app.state.settings = config
    app.state.clock = utc_now
    app.state.mailer = SmtpMailer(config)
    register_error_handlers(app)
    register_middleware(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(users_router)
    return app


app = create_app()
