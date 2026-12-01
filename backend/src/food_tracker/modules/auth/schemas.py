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
    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")
    password: Annotated[
        SecretStr, Field(min_length=12, max_length=128, description="Пароль: от 12 до 128 символов")
    ]


class ChallengeResponse(ApiModel):
    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )
    expires_at: datetime
    resend_available_at: datetime


class CodeRequest(ApiModel):
    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )
    code: Annotated[
        str, Field(pattern=r"^[0-9]{6}$", description="Одноразовый шестизначный код из письма")
    ]


class ResendRequest(ApiModel):
    challenge_id: UUID = Field(
        description="ID операции подтверждения или восстановления, выданный API"
    )


class TokenResponse(ApiModel):
    status: Literal["authenticated"] = "authenticated"
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    expires_at: datetime
    user_id: UUID


class CsrfResponse(ApiModel):
    csrf_token: str


class LoginRequest(ApiModel):
    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")
    password: Annotated[
        SecretStr, Field(min_length=1, max_length=128, description="Текущий пароль аккаунта")
    ]


class VerificationRequired(ChallengeResponse):
    status: Literal["email_verification_required"] = "email_verification_required"


class ForgotPasswordRequest(ApiModel):
    email: EmailStr = Field(description="Email аккаунта; пробелы по краям и регистр нормализуются")


class ResetPasswordRequest(CodeRequest):
    new_password: Annotated[
        SecretStr, Field(min_length=12, max_length=128, description="Пароль: от 12 до 128 символов")
    ]


class PasswordResetResponse(ApiModel):
    status: Literal["password_reset"] = "password_reset"
