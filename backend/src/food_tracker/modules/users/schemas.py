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
    breakfast: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    lunch: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    dinner: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    snack: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class UserResponse(ApiModel):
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
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Use an IANA timezone") from error
        return value
