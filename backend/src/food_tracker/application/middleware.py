"""Общие действия вокруг HTTP-запросов: requestId, no-store и задержка auth POST.

main.create_app вызывает register_middleware один раз для каждого экземпляра приложения.
После регистрации FastAPI вызывает request_id для запросов; middleware не проверяет JWT
и не заменяет зависимость CurrentUser у защищённых ручек.
"""

import asyncio
import time
from uuid import uuid4

from fastapi import FastAPI, Request


def register_middleware(app: FastAPI) -> None:
    """Зарегистрировать HTTP-обёртку при сборке приложения.

    Используется: main.create_app один раз на экземпляр API.
    Параметр app — экземпляр FastAPI; возвращает None. Регистрация сама запрос не выполняет.
    """

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        """Сопроводить запрос идентификатором и общими заголовками ответа.

        Используется: FastAPI для HTTP-запросов после register_middleware.
        Параметры: request — текущий HTTP-запрос; call_next — вызов следующего обработчика.
        Возвращает его ответ с X-Request-ID, no-store для auth/users и задержкой auth POST.
        Cookie/JWT/права пользователя эта функция не проверяет.
        """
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
