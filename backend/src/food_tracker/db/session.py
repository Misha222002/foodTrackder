"""Подключение к PostgreSQL и выдача отдельной AsyncSession на HTTP-запрос.

lifespan создаёт engine и фабрику сессий; Depends(get_session) использует фабрику из app.state.
Границами бизнес-транзакций управляют сервисы, а не этот модуль.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from food_tracker.core.config import Settings


def create_engine(settings: Settings):
    """Создать async engine PostgreSQL с проверкой соединений и таймаутами.

    Используется: application.lifespan.
    Параметры: settings — Settings с URL postgresql+psycopg.
    Возвращает AsyncEngine; dispose выполняется при остановке приложения.
    """
    return create_async_engine(
        str(settings.database_url),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"},
    )


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Выдать одну AsyncSession на запрос и освободить её после обработки.

    Используется: Depends в auth/users/health.
    Параметры: request — HTTP-контекст с app.state.session_factory.
    Async generator выдаёт session; FastAPI кеширует зависимость в рамках запроса, транзакцией
    управляет сервис.
    """
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with factory() as session:
        yield session
