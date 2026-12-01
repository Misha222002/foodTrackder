# Подключение к PostgreSQL и ORM-основа

- [base.py](base.py) — общий SQLAlchemy Base, metadata и имена ограничений; используется моделями и Alembic.
- [session.py](session.py) — создание async engine и Depends(get_session) для сессии HTTP-запроса.

Engine/фабрику сессий создаёт [lifespan](../application/lifespan.py), бизнес-транзакциями
управляют сервисы. Таблицы User/auth находятся рядом со сценариями в modules; схема
изменяется явными [миграциями](../../../migrations/README.md), не импортом модели.
[На уровень выше](../README.md).
