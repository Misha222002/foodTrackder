"""Общий формат DTO для HTTP API разных предметных модулей.

ApiModel используется схемами auth/users: Python-поля snake_case превращаются в camelCase
JSON, неизвестные поля запрещены. Таблицы БД и правила авторизации здесь не описываются.
"""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Общая DTO: camelCase в JSON, snake_case в Python, запрет неизвестных полей."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
