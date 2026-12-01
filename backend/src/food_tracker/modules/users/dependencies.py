"""Создание UserService с сессией текущего HTTP-запроса и часами приложения.

FastAPI вызывает get_user_service через Depends в users/router.py. Проверку личности
выполняет отдельная auth-зависимость CurrentUser.
"""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from food_tracker.db.session import get_session
from food_tracker.modules.users.service import UserService


def get_user_service(request: Request, session: Annotated[AsyncSession, Depends(get_session)]):
    """Создать UserService с зависимостями текущего запроса.

    Используется: users.router через Service.
    Параметры: request — контекст с clock; session — AsyncSession через Depends(get_session).
    Возвращает UserService; проверку личности выполняет CurrentUser отдельно.
    """
    return UserService(session, request.app.state.clock)


Service = Annotated[UserService, Depends(get_user_service)]
