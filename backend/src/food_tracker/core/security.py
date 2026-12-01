"""Вспомогательные операции авторизации: пароли, JWT, HMAC и CSRF.

Вызываются явно AuthService, auth/dependencies.py, auth/router.py и почтовым адаптером.
Это не middleware и не автоматическая общая проверка всех HTTP-ручек.
Защищённая ручка подключает CurrentUser: он вызывает AuthService.current_user, который
проверяет access через decode_token, затем читает пользователя и активный сеанс из БД.
Публичные ручки имеют собственные зависимости; право менять конкретные данные проверяет
предметный сервис. Чистая проверка подписи JWT сама по себе этого права не предоставляет.
"""

import hashlib
import hmac
import secrets
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

import anyio
import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from food_tracker.core.config import Settings
from food_tracker.core.errors import DomainError

PASSWORD_HASHER = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16, type=Type.ID
)


DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash("a fixed dummy password for timing")


def secret(settings: Settings, name: str) -> str:
    """Получить обязательное секретное значение из конфигурации сервера.

    Используется: конструктором AuthService, функциями этого файла и SMTP/outbox-адаптером.
    Параметры: settings — серверные Settings; name — внутреннее имя SecretStr-поля,
    например access_jwt_secret или smtp_password, а не имя из пользовательского запроса.
    Возвращает строку для криптобиблиотеки/SMTP; при None поднимает DomainError 503.
    Функция не генерирует ключ и не сохраняет его в .env.
    """
    value = getattr(settings, name)
    if value is None:
        raise DomainError(503, "AUTH_NOT_CONFIGURED", "Авторизация ещё не настроена на сервере")
    return value.get_secret_value()


async def hash_password(password: str) -> str:
    """Получить Argon2id-хеш пароля для хранения в таблице User.

    Используется: AuthService.register и reset_password при установке пароля.
    Параметр password — исходный пароль пользователя после проверки DTO.
    Возвращает строку с солью и параметрами Argon2id; тяжёлая операция идёт в рабочем потоке.
    Восстановить исходный пароль из хеша этот API не позволяет.
    """
    return await anyio.to_thread.run_sync(PASSWORD_HASHER.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    """Сравнить введённый пароль с сохранённым Argon2id-хешем.

    Используется: AuthService.login и продолжением неподтверждённой регистрации.
    Параметры: password_hash — хеш из БД либо dummy-хеш; password — введённый пароль.
    Возвращает bool; неверный/повреждённый хеш даёт False. Аккаунт и сеанс не проверяет.
    """

    def verify():
        """Выполнить проверку Argon2id в функции, передаваемой рабочему потоку.

        Используется: только внешней verify_password через anyio.to_thread.run_sync.
        Параметров нет; password_hash и password берутся из замыкания verify_password.
        Возвращает bool и превращает ошибки проверки/формата хеша в False.
        """
        try:
            return PASSWORD_HASHER.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    return await anyio.to_thread.run_sync(verify)


def digest(value: str) -> str:
    """Получить SHA-256-отпечаток refresh-токена, не сохраняя исходный токен в БД.

    Используется: AuthService.issue_tokens, refresh и logout для истории refresh.
    Параметр value — полная строка refresh-токена; возвращает hex-строку отпечатка.
    Для хранения паролей используется отдельный hash_password с Argon2id.
    """
    return hashlib.sha256(value.encode()).hexdigest()


def keyed_digest(key: str, value: str) -> str:
    """Вычислить HMAC-SHA256: отпечаток значения с серверным секретным ключом.

    Используется: code_digest/CSRF и AuthService для ключей аккаунта, лимитов и блокировок.
    Параметры: key — серверный секрет; value — строка кода/идентификатора/подписываемых данных.
    Возвращает hex-строку; значение не шифрует и право доступа самостоятельно не определяет.
    """
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def code_digest(
    settings: Settings, challenge_id: UUID, user_id: UUID | None, purpose: str, code: str
):
    """Привязать отпечаток кода к конкретной операции и её назначению.

    Используется: AuthService.set_code и check_code при выпуске/проверке challenge.
    Параметры: settings — HMAC-ключ сервера; challenge_id — UUID операции;
    user_id — UUID аккаунта либо None для неприменимого challenge;
    purpose — verify_email/reset_password; code — строка шестизначного кода.
    Возвращает HMAC для БД/сравнения. Срок и число попыток проверяет AuthService.
    """
    return keyed_digest(
        secret(settings, "code_hmac_secret"), f"{challenge_id}:{user_id}:{purpose}:{code}"
    )


def encode_token(
    settings: Settings,
    kind: Literal["access", "refresh"],
    user_id: UUID,
    session_id: UUID,
    now: datetime,
    expires_at: datetime,
    *,
    jti: UUID | None = None,
    role: str | None = None,
) -> tuple[str, UUID]:
    """Создать подписанный JWT access или refresh для конкретного сеанса.

    Используется: AuthService.issue_tokens при подтверждении, входе и ротации refresh.
    Параметры: settings — ключи/issuer/audience; kind — access или refresh;
    user_id — UUID пользователя; session_id — UUID сеанса; now — момент выпуска;
    expires_at — момент окончания; jti — ID токена, при None генерируется UUID;
    role — серверная роль для access, для refresh не включается в payload.
    Возвращает пару (JWT-строка, UUID токена). Подпись не скрывает содержимое JWT;
    запись сеанса/отпечатка и выбор срока выполняет AuthService.
    """
    token_id = jti or uuid4()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": str(token_id),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.access_audience if kind == "access" else settings.refresh_audience,
        "token_type": kind,
    }
    if kind == "access":
        payload["role"] = role
    token = jwt.encode(payload, secret(settings, f"{kind}_jwt_secret"), algorithm="HS256")
    return token, token_id


def decode_token(settings: Settings, token: str, kind: Literal["access", "refresh"], now: datetime):
    """Проверить JWT и вернуть claims без выдачи доступа к данным автоматически.

    Используется: AuthService.current_user/session_claims, refresh и logout.
    Параметры: settings — доверенные ключи/issuer/audience; token — JWT из Bearer/cookie;
    kind — ожидаемый access или refresh; now — серверное время для проверки iat/exp.
    Проверяет подпись, назначение, обязательные поля, UUID, роль access и срок.
    Возвращает claims либо поднимает DomainError 401. Далее AuthService проверяет БД:
    существование пользователя, подтверждение почты, состояние и срок сеанса.
    """
    try:
        payload = jwt.decode(
            token,
            secret(settings, f"{kind}_jwt_secret"),
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.access_audience if kind == "access" else settings.refresh_audience,
            options={
                "require": ["sub", "sid", "jti", "iat", "exp", "iss", "aud", "token_type"],
                "verify_exp": False,
                "verify_iat": False,
                "strict_aud": True,
            },
        )
        if payload["token_type"] != kind:
            raise ValueError("Wrong token purpose")
        for field in ("sub", "sid", "jti"):
            if not isinstance(payload[field], str):
                raise ValueError("Invalid identifier")
            UUID(payload[field])
        if type(payload["iat"]) is not int or type(payload["exp"]) is not int:
            raise ValueError("Invalid timestamps")
        if payload["iat"] > now.timestamp() or payload["exp"] <= now.timestamp():
            raise ValueError("Inactive token")
        if payload["exp"] <= payload["iat"]:
            raise ValueError("Invalid lifetime")
        if kind == "access" and payload.get("role") not in ("USER", "ADMIN"):
            raise ValueError("Invalid role")
        return payload
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as error:
        raise DomainError(401, "SESSION_EXPIRED", "Войдите в аккаунт заново") from error


def create_csrf(settings: Settings, now: datetime) -> str:
    """Создать подписанный CSRF-токен со случайной частью и временем выпуска.

    Используется: auth/router.csrf при GET /auth/csrf, если прежний токен непригоден.
    Параметры: settings — CSRF-ключ сервера; now — текущее серверное время.
    Возвращает строку. В cookie/JSON её записывает роутер; JWT и пользователя не проверяет.
    """
    body = f"{secrets.token_urlsafe(32)}.{int(now.timestamp())}"
    return f"{body}.{keyed_digest(secret(settings, 'csrf_secret'), body)}"


def valid_csrf(settings: Settings, token: str, now: datetime) -> bool:
    """Проверить структуру, подпись и срок одного CSRF-токена.

    Используется: auth/router.csrf для повторного использования и require_csrf для auth POST.
    Параметры: settings — CSRF-ключ и TTL; token — строка из cookie; now — серверное время.
    Возвращает bool. Совпадение cookie с X-CSRF-Token и разрешённый Origin проверяются
    отдельно в dependencies.require_csrf; сама эта функция HTTP-запрос не получает.
    """
    try:
        nonce, timestamp, signature = token.split(".")
        age = now.timestamp() - int(timestamp)
        return (
            len(nonce) >= 32
            and 0 <= age < settings.csrf_ttl_seconds
            and hmac.compare_digest(
                signature, keyed_digest(secret(settings, "csrf_secret"), f"{nonce}.{timestamp}")
            )
        )
    except (ValueError, TypeError):
        return False
