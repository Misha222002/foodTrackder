"""Контракт профиля: публичный ответ и разрешённые поля изменения настроек.

Используется users/router.py и UserService. Проверяет HH:mm и IANA-пояс; изменение роли,
email или чужого пользователя через ProfileRequest не предусмотрено.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from food_tracker.api.schemas import ApiModel


class MealTimes(ApiModel):
    """Проверить местное время приёмов пищи в едином формате HH:mm.

    Используется: ProfileRequest и UserResponse.
    Параметры: breakfast/lunch/dinner/snack — строки времени 00:00–23:59.
    Описывает настройки по умолчанию, не календарные даты будущих записей.
    """

    breakfast: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    lunch: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    dinner: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    snack: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class UserResponse(ApiModel):
    """Выдать публичный профиль без пароля и внутренних сеансов.

    Используется: GET/PUT /users/me.
    Параметры: id/email/email_verified_at/role — аккаунт; display_name/timezone/meal_times —
    настройки; revision — версия.
    Pydantic сериализует разрешённые поля, в том числе из ORM User.
    """

    id: UUID
    email: str
    email_verified_at: datetime
    role: Literal["USER", "ADMIN"]
    display_name: str
    timezone: str
    meal_times: MealTimes = Field(
        description="Время приёмов пищи по умолчанию в местном времени HH:mm"
    )
    revision: int


class ProfileRequest(ApiModel):
    """Ограничить обновление профиля только настройками пользователя.

    Используется: PUT /users/me перед UserService.
    Параметры: display_name — имя до 100 символов; timezone — IANA-пояс; meal_times — MealTimes.
    Дополнительные поля запрещены; роль, email и владелец через эту форму не меняются.
    """

    display_name: Annotated[
        str, Field(max_length=100, description="Отображаемое имя; пробелы по краям удаляются")
    ]
    timezone: Annotated[
        str, Field(max_length=100, description="Часовой пояс IANA, например Europe/Moscow")
    ]
    meal_times: MealTimes = Field(
        description="Время приёмов пищи по умолчанию в местном времени HH:mm"
    )

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        """Отклонить неизвестный часовой пояс до сохранения профиля.

        Используется: Pydantic по @field_validator при создании ProfileRequest.
        Параметры: cls — класс DTO; value — строка IANA-пояса, например Europe/Moscow.
        Возвращает исходный пояс либо ValueError; правило преобразуется в ошибку поля 422.
        """
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Use an IANA timezone") from error
        return value
