"""Жизненный цикл ресурсов API: что открыть при старте и закрыть при остановке.

main.create_app передаёт lifespan в FastAPI. FastAPI выполняет часть до yield при запуске,
а часть после yield при остановке. Пул БД и worker создаются здесь, не при импорте пакета.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from food_tracker.db.session import create_engine
from food_tracker.modules.auth.mail import mail_worker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Открыть ресурсы перед обслуживанием запросов и закрыть при остановке.

    Используется: FastAPI(lifespan=lifespan) в main.create_app; тесты входят в этот же контекст.
    Параметр app — экземпляр FastAPI с settings/mailer/clock в app.state.
    До yield создаёт пул БД/фабрику сессий и при настройке worker запускает фоновую задачу.
    После yield отменяет worker и освобождает engine. HTTP-body функция не получает.
    """
    config = app.state.settings
    engine = create_engine(config)
    app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    task = None
    if config.mail_worker_enabled and config.mail_encryption_key:
        task = asyncio.create_task(
            mail_worker(app.state.session_factory, config, app.state.mailer, app.state.clock)
        )
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await engine.dispose()
