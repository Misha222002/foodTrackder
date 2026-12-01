"""Контракт ошибок API и исключение ожидаемого отказа бизнес-сценария.

Сервисы/dependencies поднимают DomainError; application/error_handlers превращает его
в безопасный JSON ApiError. Этот модуль не обрабатывает запросы самостоятельно.
"""

from typing import Any

from pydantic import BaseModel


class ApiError(BaseModel):
    """Согласовать формат ошибки сервера для клиента и OpenAPI.

    Используется: контроллеры/обработчики ошибок и схемы responses.
    Параметры: code — машинный код; message — текст; details — безопасные детали; requestId — ID
    запроса.
    Pydantic-модель сериализуется в JSON; не содержит исходные секретные значения.
    """

    code: str
    message: str
    details: dict[str, Any]
    requestId: str


class DomainError(Exception):
    """Передать ожидаемый отказ сценария до HTTP-обработчика без сборки ответа в сервисе.

    Используется: AuthService/UserService/dependencies.
    Параметры: status — HTTP-статус; code — код; message — текст; details — необязательные детали.
    application.error_handlers преобразует исключение в единый ApiError.
    """

    def __init__(self, status: int, code: str, message: str, details: dict[str, Any] | None = None):
        """Сохранить данные ожидаемой ошибки для общего HTTP-обработчика.

        Используется: raise DomainError в сервисах и зависимостях.
        Параметры: self — исключение; status — статус; code — код; message — текст; details —
        словарь либо None.
        Нормализует отсутствие details в пустой словарь; Exception содержит машинный code.
        """
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
