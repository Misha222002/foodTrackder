"""Входные/выходные DTO регистрации, кодов, входа и восстановления пароля.

FastAPI использует их в auth/router.py для проверки формы запросов и документации OpenAPI.
Проверка формата email/кода не заменяет проверки аккаунта и срока кода в AuthService.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import EmailStr, Field, SecretStr

from food_tracker.api.schemas import ApiModel


class RegisterRequest(ApiModel):
    """Проверить форму регистрации до обращения к аккаунту в БД.

    Используется: auth.router и OpenAPI.
    Параметры: email — адрес; password — SecretStr длиной 12–128.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")
    password: Annotated[
        SecretStr, Field(min_length=12, max_length=128, description="Пароль: от 12 до 128 символов")
    ]


class ChallengeResponse(ApiModel):
    """Сообщить клиенту ID операции и время действия без выдачи кода.

    Используется: auth.router и OpenAPI.
    Параметры: challenge_id — UUID; expires_at — срок; resend_available_at — время повторной
    отправки.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )
    expires_at: datetime
    resend_available_at: datetime


class CodeRequest(ApiModel):
    """Проверить форму подтверждения email или кода восстановления.

    Используется: auth.router и OpenAPI.
    Параметры: challenge_id — UUID операции; code — строка из шести цифр.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )
    code: Annotated[
        str, Field(pattern=r"^[0-9]{6}$", description="Одноразовый шестизначный код из письма")
    ]


class ResendRequest(ApiModel):
    """Привязать повторную отправку к уже начатой операции.

    Используется: auth.router и OpenAPI.
    Параметры: challenge_id — UUID подтверждения, произвольный email не принимается.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )


class TokenResponse(ApiModel):
    """Описать успешную авторизацию и access без раскрытия refresh в JSON.

    Используется: auth.router и OpenAPI.
    Параметры: status/token_type — метки; access_token — JWT; expires_in/expires_at — срок;
    user_id — UUID.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    status: Literal["authenticated"] = "authenticated"
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    expires_at: datetime
    user_id: UUID


class CsrfResponse(ApiModel):
    """Выдать CSRF-токен для заголовка последующих auth POST.

    Используется: auth.router и OpenAPI.
    Параметры: csrf_token — подписанная строка, соответствующая cookie.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    csrf_token: str


class LoginRequest(ApiModel):
    """Проверить форму обычного входа.

    Используется: auth.router и OpenAPI.
    Параметры: email — адрес; password — текущий SecretStr длиной 1–128.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")
    password: Annotated[
        SecretStr, Field(min_length=1, max_length=128, description="Текущий пароль аккаунта")
    ]


class VerificationRequired(ChallengeResponse):
    """Направить владельца неподтверждённого аккаунта к проверке email без access.

    Используется: auth.router и OpenAPI.
    Параметры: поля ChallengeResponse и status=email_verification_required.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    status: Literal["email_verification_required"] = "email_verification_required"


class ForgotPasswordRequest(ApiModel):
    """Проверить адрес для запроса восстановления пароля.

    Используется: auth.router и OpenAPI.
    Параметры: email — адрес аккаунта, существование проверит сервис.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")


class ResetPasswordRequest(CodeRequest):
    """Проверить форму смены пароля по коду восстановления.

    Используется: auth.router и OpenAPI.
    Параметры: challenge_id/code — операция и код; new_password — SecretStr длиной 12–128.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    new_password: Annotated[
        SecretStr, Field(min_length=12, max_length=128, description="Пароль: от 12 до 128 символов")
    ]


class PasswordResetResponse(ApiModel):
    """Сообщить о смене пароля без автоматического открытия сеанса.

    Используется: auth.router и OpenAPI.
    Параметры: status — password_reset.
    Описывает форму данных; состояние аккаунта и сеанса проверяет AuthService.
    """

    status: Literal["password_reset"] = "password_reset"
