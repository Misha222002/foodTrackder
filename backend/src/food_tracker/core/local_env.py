"""Сохранить настройки при явном запуске локального установочного скрипта.

Единственный рабочий вызов: scripts/setup_mail_ru.py после успешной проверки SMTP-входа.
Пример ситуации: разработчик запускает скрипт в терминале, вводит пароль приложения,
и скрипт сохраняет SMTP-настройки, не затрагивая параметры БД и ключи авторизации.
HTTP-ручки, main.create_app и worker этот файл не используют и .env не редактируют.
Ручное редактирование .env допустимо: тогда эта вспомогательная функция не нужна.
Замена через временный файл предотвращает частичную перезапись при ошибке до os.replace.
"""

import os
import re
import tempfile
from pathlib import Path


def update_env(path: Path, values: dict[str, str]) -> None:
    """Обновить выбранные настройки локального файла без перезаписи остальных.

    Используется: только scripts/setup_mail_ru.py после успешного SMTP-входа и unit-тестами.
    Параметры: path — локальный путь backend/.env или frontend/.env;
    values — словарь имён переменных и строковых значений, подготовленный setup-скриптом.
    Сохраняет остальные строки, экранирует значения, запрещает symlink/переносы внутри значения.
    Пишет временный файл с правами 0600 и заменяет исходный через os.replace; при ошибке
    до замены исходный файл остаётся целым. Не изменяет os.environ работающего процесса.
    Возвращает None; ошибок файловой системы не скрывает. Из HTTP-ручек не вызывается.
    """
    if path.is_symlink():
        raise ValueError("Refusing to replace a symlinked .env")
    if any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError("Environment values must fit on one line")
    current = path.read_text() if path.exists() else ""
    remaining = dict(values)

    def assignment(key, value):
        """Сформировать одну строку key='value' с экранированием для .env.

        Используется: только update_env при сборке содержимого файла.
        Параметры: key — имя настройки из словаря values; value — её строковое значение.
        Возвращает строку с завершающим переводом строки; сама файл не читает и не записывает.
        """
        escaped = value.replace("\\", "\\\\").replace("'", "\\'")
        return f"{key}='{escaped}'\n"

    lines = []
    for line in current.splitlines(keepends=True):
        match = re.match(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=", line)
        if match and match[1] in values:
            if match[1] in remaining:
                lines.append(assignment(match[1], remaining.pop(match[1])))
        else:
            lines.append(line)
    if lines and not lines[-1].endswith("\n"):
        lines.append("\n")
    lines.extend(assignment(key, value) for key, value in remaining.items())
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".env.", delete=False
        ) as file:
            temporary = Path(file.name)
            file.write("".join(lines))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
