# Изменение структуры базы данных

Alembic последовательно применяет версионируемые изменения схемы PostgreSQL.
Сюда заходят при добавлении/изменении таблиц и при установке новой версии backend.

- [env.py](env.py) — запуск Alembic с Settings и metadata ORM; импортирует auth/users models.
- [script.py.mako](script.py.mako) — шаблон нового файла миграции.
- [versions](versions/README.md) — сами изменения схемы с upgrade/downgrade и зависимостью ревизий.

Команды из backend/: `uv run alembic upgrade head` применяет изменения,
`uv run alembic check` сравнивает ORM со схемой. Автогенерацию миграции проверяют перед
применением. `env.py` — версионируемый код; он не является секретным файлом `.env`.
[На уровень выше](../README.md).
