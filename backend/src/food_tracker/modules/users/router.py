"""HTTP-контроллер текущего профиля GET/PUT /api/v1/users/me.

main.create_app подключает router; CurrentUser проверяет вход до выполнения ручки.
Контроллер оформляет ETag/If-Match, сохранение и транзакция находятся в UserService.
"""

from typing import Annotated

from fastapi import APIRouter, Header, Response

from food_tracker.core.errors import ApiError
from food_tracker.modules.auth.dependencies import CurrentUser
from food_tracker.modules.users.dependencies import Service
from food_tracker.modules.users.schemas import ProfileRequest, UserResponse

router = APIRouter(
    prefix="/api/v1/users",
    tags=["users"],
    responses={status: {"model": ApiError} for status in (401, 403, 412, 422, 428, 503)},
)


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser, response: Response):
    """Получить профиль текущего пользователя и его версию в ETag.

    Параметры:
    - user: пользователь, проверенный по Bearer access-токену; чужой ID не принимается.
    - response: HTTP-ответ, в который записывается ETag для последующего сохранения.
    """
    response.headers["ETag"] = f'"profile-{user.revision}"'
    return UserResponse.model_validate(user, from_attributes=True)


@router.put("/me", response_model=UserResponse)
async def update_me(
    body: ProfileRequest,
    response: Response,
    user: CurrentUser,
    service: Service,
    if_match: Annotated[
        str | None, Header(description='ETag последнего GET /users/me, например "profile-1"')
    ] = None,
):
    """Сохранить свои настройки, не затирая изменения из другого окна.

    Параметры:
    - body: displayName — имя; timezone — IANA-пояс; mealTimes — время приёмов в HH:mm.
    - response: HTTP-ответ для новой версии ETag после сохранения.
    - user: текущий пользователь, определённый по Bearer access-токену.
    - service: сервис профиля, предоставляемый сервером.
    - if_match: заголовок If-Match с ETag последнего GET /users/me; без него 428,
      при несовпадении версии 412.
    """
    dto = await service.update_profile(user.id, body, if_match)
    response.headers["ETag"] = f'"profile-{dto.revision}"'
    return dto
