"""Сохранение настроек текущего пользователя с защитой от потери изменений.

users/router.py передаёт ID проверенного пользователя, ProfileRequest и ожидаемый ETag.
Сервис блокирует строку и проверяет версию перед записью; при конфликте возвращается 412.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from food_tracker.core.clock import Clock
from food_tracker.core.errors import DomainError
from food_tracker.modules.users.models import User
from food_tracker.modules.users.schemas import ProfileRequest, UserResponse


class UserService:
    """Сценарии профиля: транзакции, проверка версии и сохранение настроек."""

    def __init__(self, db: AsyncSession, clock: Clock):
        self.db = db
        self.clock = clock

    async def update_profile(
        self, user_id: UUID, body: ProfileRequest, expected_etag: str | None
    ) -> UserResponse:
        """Сохранить профиль user_id, если expected_etag совпадает с текущей версией.

        body содержит имя, IANA-пояс и время приёмов пищи; при конфликте ввод не сохраняется.
        """
        if not expected_etag:
            raise DomainError(428, "REVISION_REQUIRED", "Загрузите актуальный профиль")
        # Проверка access-токена уже открыла транзакцию чтения на этой сессии.
        await self.db.rollback()
        async with self.db.begin():
            current = await self.db.get(User, user_id, with_for_update=True)
            if current is None:
                raise DomainError(401, "UNAUTHENTICATED", "Войдите в аккаунт")
            if expected_etag != f'"profile-{current.revision}"':
                raise DomainError(
                    412,
                    "PROFILE_REVISION_CONFLICT",
                    "Профиль изменён в другом окне",
                    {"currentRevision": current.revision},
                )
            current.display_name = body.display_name.strip()
            current.timezone = body.timezone
            current.meal_times = body.meal_times.model_dump()
            current.revision += 1
            current.updated_at = self.clock()
            dto = UserResponse.model_validate(current, from_attributes=True)
        return dto
