"""Зависимости auth-ручек и явная проверка текущего пользователя для других модулей.

CurrentUser подключается через Depends и вызывает AuthService.current_user по Bearer.
require_csrf проверяет Origin и пару cookie/header на auth POST. Эти зависимости действуют
там, где явно подключены; автоматически все endpoints они не закрывают.
"""

import hmac
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from food_tracker.core.errors import DomainError
from food_tracker.core.security import valid_csrf
from food_tracker.db.session import get_session
from food_tracker.modules.auth.cookies import COOKIE_CSRF
from food_tracker.modules.auth.service import AuthService
from food_tracker.modules.users.models import User

bearer = HTTPBearer(auto_error=False)


def get_service(request: Request, session: Annotated[AsyncSession, Depends(get_session)]):
    """Создать AuthService с серверными настройками и сессией текущего запроса.

    Используется: auth.router и get_current_user через Service.
    Параметры: request — контекст с settings/clock; session — AsyncSession от Depends(get_session).
    Возвращает AuthService; при отсутствующих ключах конструктор поднимает 503.
    """
    return AuthService(session, request.app.state.settings, request.app.state.clock)


Service = Annotated[AuthService, Depends(get_service)]


def request_ip(request: Request):
    """Определить адрес соединения для бюджетов попыток.

    Используется: auth.router перед вызовами AuthService.
    Параметры: request — HTTP-запрос с client.host либо без client.
    Возвращает host или unknown; forwarded-заголовки должен нормализовать доверенный proxy.
    """
    # Trust the socket peer only. Forwarded headers must be sanitized by a trusted proxy.
    return request.client.host if request.client else "unknown"


def require_csrf(
    request: Request,
    origin: Annotated[str | None, Header()] = None,
    x_csrf_token: Annotated[str | None, Header()] = None,
):
    """Отклонить auth POST с чужим Origin или неверной парой CSRF cookie/header.

    Используется: auth.router через Depends(require_csrf).
    Параметры: request — cookie/настройки/часы; origin — заголовок Origin; x_csrf_token —
    X-CSRF-Token.
    Возвращает None либо 403; вызывает valid_csrf для подписи/срока, JWT пользователя не проверяет.
    """
    settings = request.app.state.settings
    if origin not in settings.auth_allowed_origins:
        raise DomainError(403, "ORIGIN_FORBIDDEN", "Источник запроса не разрешён")
    cookie, header = request.cookies.get(COOKIE_CSRF, ""), (x_csrf_token or "")
    if (
        len(cookie) > 512
        or len(header) > 512
        or not cookie.isascii()
        or not header.isascii()
        or not cookie
        or not hmac.compare_digest(cookie, header)
        or not valid_csrf(settings, cookie, request.app.state.clock())
    ):
        raise DomainError(403, "CSRF_INVALID", "Обновите страницу и повторите запрос")


async def get_current_user(
    service: Service, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
):
    """Получить пользователя защищённой ручки по Bearer и активному сеансу.

    Используется: CurrentUser в users.router и будущих защищённых контроллерах.
    Параметры: service — AuthService; credentials — разобранный Authorization либо None.
    Возвращает User из service.current_user; отсутствие Bearer даёт 401.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise DomainError(401, "UNAUTHENTICATED", "Войдите в аккаунт")
    return await service.current_user(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]
