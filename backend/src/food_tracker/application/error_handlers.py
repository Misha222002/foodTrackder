from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from food_tracker.core.errors import DomainError
from food_tracker.modules.auth.cookies import clear_refresh_cookie


async def domain_error(request: Request, error: DomainError):
    """Преобразовать отказ сценария в общий API-ответ и нужные HTTP-заголовки."""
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
    """Вернуть ошибки полей без паролей, кодов и других входных значений."""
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
    """Скрыть детали подключения и SQL за безопасным ответом 503."""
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
    """Подключить единый формат ошибок к приложению."""
    app.add_exception_handler(DomainError, domain_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(SQLAlchemyError, database_error)
