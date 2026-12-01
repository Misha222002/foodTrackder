"""Initialize migration history without speculative domain tables."""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Зафиксировать исходную пустую ревизию.

    Используется: alembic upgrade по цепочке ревизий.
    Параметры: нет; соединение предоставляет Alembic.
    Не изменяет предметные таблицы.
    """
    pass


def downgrade() -> None:
    """Отменить исходную пустую ревизию.

    Используется: alembic downgrade по цепочке ревизий.
    Параметры: нет; соединение предоставляет Alembic.
    Не изменяет предметные таблицы.
    """
    pass
