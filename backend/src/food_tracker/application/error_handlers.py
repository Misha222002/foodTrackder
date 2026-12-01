"""Единое представление ожидаемых ошибок сценариев, ввода и БД в HTTP API.

main.create_app вызывает register_error_handlers. Затем FastAPI выбирает обработчик по
типу исключения; ни роутеру, ни сервису не нужно вручную вызывать эти функции.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from food_tracker.core.errors import DomainError
from food_tracker.modules.auth.cookies import clear_refresh_cookie


async def domain_error(request: Request, error: DomainError):
    """Преобразовать ожидаемый отказ сценария в единый JSON API.

    Используется: FastAPI после регистрации обработчика DomainError в create_app.
    Параметры: request — HTTP-контекст с requestId; error — DomainError от сервиса/dependency.
    Возвращает JSONResponse со статусом/кодом/сообщением/деталями, Retry-After для 429;
    при 401 на refresh удаляет его cookie. Правила сценария здесь повторно не проверяются.
    """
    headers = {}
    if error.status == 429:
        headers["Retry-After"] = str(error.details.get("retryAfterSeconds", 60))
    response = JSONResponse(
        status_code=error.status,
        headers=headers,
        content={
            "code": error.code,
            "message": error.message,
            "details": error.details,
            "requestId": request.state.request_id,
        },
    )

    if error.status == 401 and request.url.path == "/api/v1/auth/refresh":
        clear_refresh_cookie(response)
    return response


async def validation_error(request: Request, error: RequestValidationError):
    """Вернуть ошибки полей без раскрытия входных паролей/кодов/токенов.

    Используется: FastAPI при RequestValidationError после проверки DTO/параметров запроса.
    Параметры: request — контекст с requestId; error — ошибки проверки входящего запроса.
    Возвращает JSONResponse 422 с безопасными сведениями о полях. .env не проверяет.
    """
    # Never serialize Pydantic input: it can contain a password/code/token.
    fields = [
        {
            "path": ".".join(str(v) for v in e["loc"][1:]),
            "message": "Проверьте значение поля",
            "type": e["type"],
        }
        for e in error.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Проверьте поля формы",
            "details": {"fields": fields},
            "requestId": request.state.request_id,
        },
    )


async def database_error(request: Request, error: SQLAlchemyError):
    """Скрыть детали SQL и подключения за ответом о временной недоступности.

    Используется: FastAPI для необработанного SQLAlchemyError после регистрации обработчика.
    Параметры: request — контекст с requestId; error — исключение SQLAlchemy, не тело запроса.
    Возвращает JSONResponse 503 без DSN, SQL и секретных параметров исключения.
    """
    return JSONResponse(
        status_code=503,
        content={
            "code": "DATABASE_UNAVAILABLE",
            "message": "Сервис временно недоступен",
            "details": {},
            "requestId": request.state.request_id,
        },
    )


def register_error_handlers(app: FastAPI) -> None:
    """Подключить преобразование ожидаемых исключений в HTTP-ответы.

    Используется: main.create_app при сборке каждого экземпляра API.
    Параметр app — FastAPI, которому регистрируются три обработчика; возвращает None.
    При запросе нужный обработчик выбирает FastAPI по типу исключения.
    """
    app.add_exception_handler(DomainError, domain_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(SQLAlchemyError, database_error)
