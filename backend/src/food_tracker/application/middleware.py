import asyncio
import time
from uuid import uuid4

from fastapi import FastAPI, Request


def register_middleware(app: FastAPI) -> None:
    """Подключить общую обработку входящих запросов и исходящих ответов."""

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        """Проставить requestId, запрет кеширования и задержку публичных auth POST."""
        request.state.request_id = str(uuid4())
        started = time.monotonic()
        response = await call_next(request)
        if request.url.path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
            if request.method == "POST":
                await asyncio.sleep(
                    max(
                        0,
                        app.state.settings.auth_min_response_seconds - (time.monotonic() - started),
                    )
                )
        elif request.url.path.startswith("/api/v1/users"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        return response
