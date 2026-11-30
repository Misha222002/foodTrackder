import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from food_tracker.db.session import create_engine
from food_tracker.modules.auth.mail import mail_worker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Открыть пул БД и запустить почтовый worker; освободить их при остановке."""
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
