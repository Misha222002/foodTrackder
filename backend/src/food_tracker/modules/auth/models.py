"""ORM-таблицы подтверждения почты, сеансов, refresh-истории, лимитов и outbox.

AuthService и почтовый worker читают/изменяют их в PostgreSQL. Публичный JSON API описан
отдельно в schemas.py; пароль и refresh в открытом виде эти таблицы не хранят.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from food_tracker.db.base import Base


class EmailChallenge(Base):
    """Хранить проверяемый одноразовый код и учёт его использования.

    Используется: AuthService, worker и миграции.
    Параметры: id/user_id/account_key — связи; purpose — назначение; code_digest — HMAC; attempts
    — попытки;
    created_at/sent_at/expires_at/consumed_at — моменты жизненного цикла.
    SQLAlchemy-конструктор принимает именованные столбцы; изменение записи сохраняется транзакцией.
    """

    __tablename__ = "email_challenges"
    __table_args__ = (
        CheckConstraint("purpose IN ('verify_email', 'reset_password')", name="valid_purpose"),
        CheckConstraint("attempts >= 0", name="nonnegative_attempts"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    account_key: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(30))
    code_digest: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """Связать токены с отзываемым сеансом и абсолютным сроком.

    Используется: AuthService, worker и миграции.
    Параметры: id/user_id — связи; created_at/expires_at — срок; revoked_at — момент отзыва.
    SQLAlchemy-конструктор принимает именованные столбцы; изменение записи сохраняется транзакцией.
    """

    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshToken(Base):
    """Обнаруживать повтор использованного refresh по сохранённой истории.

    Используется: AuthService, worker и миграции.
    Параметры: jti/session_id — связи; token_digest — отпечаток; expires_at/used_at — сроки;
    replaced_by_jti — замена.
    SQLAlchemy-конструктор принимает именованные столбцы; изменение записи сохраняется транзакцией.
    """

    __tablename__ = "refresh_tokens"

    jti: Mapped[UUID] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"), index=True
    )
    token_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_jti: Mapped[UUID | None] = mapped_column()


class AuthRateLimit(Base):
    """Хранить общий для процессов счётчик попыток по аккаунту/IP.

    Используется: AuthService, worker и миграции.
    Параметры: bucket — HMAC ключа бюджета; window_started_at/expires_at — окно; count — число
    попыток.
    SQLAlchemy-конструктор принимает именованные столбцы; изменение записи сохраняется транзакцией.
    """

    __tablename__ = "auth_rate_limits"

    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    count: Mapped[int] = mapped_column(Integer)


class EmailOutbox(Base):
    """Сохранить письмо вместе с изменением аккаунта и доставить с повтором.

    Используется: AuthService, worker и миграции.
    Параметры: id/user_id/challenge_id — связи; recipient — адрес; encrypted_payload — тело;
    attempts — попытки;
    available_at/expires_at/leased_until/sent_at — планирование и доставка.
    SQLAlchemy-конструктор принимает именованные столбцы; изменение записи сохраняется транзакцией.
    """

    __tablename__ = "email_outbox"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    challenge_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("email_challenges.id", ondelete="CASCADE"), index=True
    )
    recipient: Mapped[str | None] = mapped_column(String(320))
    encrypted_payload: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
