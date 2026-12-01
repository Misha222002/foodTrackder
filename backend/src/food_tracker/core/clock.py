"""Общий источник UTC-времени, передаваемый сценариям вместо скрытого чтения часов.

main.create_app задаёт utc_now в app.state.clock; тесты подменяют его для проверки сроков
кодов и токенов без ожидания реальных минут.
"""

from collections.abc import Callable
from datetime import UTC, datetime

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    """Предоставить единый источник текущего UTC-времени.

    Используется: main.create_app как app.state.clock, сервисы и worker.
    Параметры: нет.
    Возвращает timezone-aware datetime; в тестах заменяется управляемыми часами.
    """
    return datetime.now(UTC)
