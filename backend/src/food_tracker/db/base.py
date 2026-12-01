"""Общая база SQLAlchemy-моделей, metadata и соглашение об именах ограничений.

Модели auth/users наследуют Base; Alembic использует эту metadata для сравнения схемы.
Определение модели само по себе не создаёт таблицу: нужны явные миграции.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Объединить SQLAlchemy-модели одной metadata со стабильными именами ограничений.

    Используется: ORM-модели auth/users и Alembic.
    Параметры: собственных параметров нет; подклассы принимают именованные значения mapped-столбцов.
    Наследование регистрирует таблицу в metadata, но не создаёт её в БД.
    """

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
