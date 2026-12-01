"""Общий формат DTO для HTTP API разных предметных модулей.

ApiModel используется схемами auth/users: Python-поля snake_case превращаются в camelCase
JSON, неизвестные поля запрещены. Таблицы БД и правила авторизации здесь не описываются.
"""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Задать одинаковый формат DTO разных предметных модулей.

    Используется: все DTO auth/users.
    Параметры: именованные поля конкретного подкласса, snake_case или camelCase.
    В JSON используется camelCase; неизвестные поля запрещаются, ORM-таблицы не определяются.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
