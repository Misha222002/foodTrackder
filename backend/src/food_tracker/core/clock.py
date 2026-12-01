"""Общий источник UTC-времени, передаваемый сценариям вместо скрытого чтения часов.

main.create_app задаёт utc_now в app.state.clock; тесты подменяют его для проверки сроков
кодов и токенов без ожидания реальных минут.
"""

from collections.abc import Callable
from datetime import UTC, datetime

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)
