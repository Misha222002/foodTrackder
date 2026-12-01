"""HTTP-контроллеры /api/v1/auth: регистрация, коды, вход, refresh, выход и сброс.

main.create_app подключает router. Функции принимают DTO и HTTP-контекст, вызывают
AuthService и оформляют cookie/ответ; сами бизнес-транзакции находятся в service.py.
"""

from fastapi import APIRouter, Depends, Request, Response

from food_tracker.core.errors import ApiError
from food_tracker.core.security import create_csrf, valid_csrf
from food_tracker.modules.auth.cookies import (
    COOKIE_CSRF,
    COOKIE_PATH,
    COOKIE_REFRESH,
    clear_refresh_cookie,
    cookie,
    token_response,
)
from food_tracker.modules.auth.dependencies import Service, request_ip, require_csrf
from food_tracker.modules.auth.schemas import (
    ChallengeResponse,
    CodeRequest,
    CsrfResponse,
    ForgotPasswordRequest,
    LoginRequest,
    PasswordResetResponse,
    RegisterRequest,
    ResendRequest,
    ResetPasswordRequest,
    TokenResponse,
    VerificationRequired,
)

router = APIRouter(
    prefix=COOKIE_PATH,
    tags=["auth"],
    responses={status: {"model": ApiError} for status in (400, 401, 403, 422, 429, 503)},
)


@router.get("/csrf", response_model=CsrfResponse)
async def csrf(request: Request, response: Response, service: Service):
    """Выдать CSRF-токен для последующих запросов, изменяющих состояние.

    Параметры:
    - request: текущие cookie; действительный CSRF-токен используется повторно.
    - response: HTTP-ответ для защищённой CSRF-cookie; сам токен также возвращается в JSON.
    - service: настройки и часы авторизации, предоставляемые сервером.
    """
    old = request.cookies.get(COOKIE_CSRF, "")
    now = service.clock()
    token = old if valid_csrf(service.settings, old, now) else create_csrf(service.settings, now)
    cookie(response, COOKIE_CSRF, token, service.settings.csrf_ttl_seconds)
    return CsrfResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=ChallengeResponse,
    status_code=202,
    responses={409: {"model": ApiError}},
    dependencies=[Depends(require_csrf)],
)
async def register(body: RegisterRequest, request: Request, service: Service):
    """Начать регистрацию или продолжить неподтверждённую с исходным паролем.

    Параметры:
    - body: email — адрес для подтверждения; password — пароль от 12 до 128 символов.
    - request: IP соединения для ограничения попыток.
    - service: сервис авторизации, предоставляемый сервером.

    Возвращает challengeId и сроки кода; подтверждённый email получает 409.
    Требуются разрешённый Origin и X-CSRF-Token, совпадающий с подписанной cookie.
    """
    return await service.register(body.email, body.password.get_secret_value(), request_ip(request))


@router.post("/verify-email", response_model=TokenResponse, dependencies=[Depends(require_csrf)])
async def verify_email(body: CodeRequest, request: Request, response: Response, service: Service):
    """Подтвердить почту одноразовым кодом и открыть сеанс.

    Параметры:
    - body: challengeId — ID запроса подтверждения; code — шесть цифр из письма.
    - request: IP для лимитов и часы для срока cookie.
    - response: HTTP-ответ для HttpOnly refresh-cookie; access-токен возвращается в JSON.
    - service: сервис авторизации, предоставляемый сервером.

    Требуются разрешённый Origin и X-CSRF-Token.
    """
    result = await service.verify_email(body.challenge_id, body.code, request_ip(request))
    return token_response(response, request, result)


@router.post(
    "/verification/resend", response_model=ChallengeResponse, dependencies=[Depends(require_csrf)]
)
async def resend(body: ResendRequest, request: Request, service: Service):
    """Отправить новый код подтверждения и сделать предыдущий недействительным.

    Параметры:
    - body: challengeId — ID начатого подтверждения; произвольный email не принимается.
    - request: IP соединения для лимитов отправки.
    - service: сервис авторизации, предоставляемый сервером.

    Возвращает новый challengeId и сроки; действуют интервал отправки, Origin и CSRF.
    """
    return await service.resend(body.challenge_id, request_ip(request))


@router.post(
    "/login",
    response_model=TokenResponse | VerificationRequired,
    dependencies=[Depends(require_csrf)],
)
async def login(body: LoginRequest, request: Request, response: Response, service: Service):
    """Проверить пароль и открыть сеанс либо запросить подтверждение почты.

    Параметры:
    - body: email и password — учётные данные существующего аккаунта.
    - request: IP для лимитов и часы для срока cookie.
    - response: HTTP-ответ для refresh-cookie при успешном входе.
    - service: сервис авторизации, предоставляемый сервером.

    Неподтверждённая почта получает challenge без access-токена. Нужны Origin и CSRF.
    """
    result = await service.login(body.email, body.password.get_secret_value(), request_ip(request))
    return token_response(response, request, result) if isinstance(result, tuple) else result


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(require_csrf)])
async def refresh(request: Request, response: Response, service: Service):
    """Обновить access-токен и однократно заменить refresh-токен.

    Параметры:
    - request: HttpOnly ft_refresh cookie и IP для лимитов; токен в теле не принимается.
    - response: HTTP-ответ для новой refresh-cookie с прежним предельным сроком сеанса.
    - service: сервис авторизации, предоставляемый сервером.

    Повтор использованного refresh отзывает сеанс. Требуются Origin и CSRF.
    """
    result = await service.refresh(request.cookies.get(COOKIE_REFRESH), request_ip(request))
    return token_response(response, request, result)


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
async def logout(request: Request, response: Response, service: Service):
    """Закрыть текущий сеанс и удалить refresh-cookie; повторный выход допустим.

    Параметры:
    - request: ft_refresh cookie определяет отзываемый сеанс; IP используется для лимитов.
    - response: HTTP-ответ для удаления cookie.
    - service: сервис авторизации, предоставляемый сервером.

    Успешный ответ 204 без тела. Требуются Origin и CSRF.
    """
    await service.logout(request.cookies.get(COOKIE_REFRESH), request_ip(request))
    clear_refresh_cookie(response)


@router.post(
    "/password/forgot",
    response_model=ChallengeResponse,
    status_code=202,
    responses={404: {"model": ApiError}, 409: {"model": ApiError}},
    dependencies=[Depends(require_csrf)],
)
async def forgot_password(body: ForgotPasswordRequest, request: Request, service: Service):
    """Начать восстановление пароля подтверждённого аккаунта.

    Параметры:
    - body: email — адрес аккаунта, на который отправляется код восстановления.
    - request: IP соединения для лимитов отправки.
    - service: сервис авторизации, предоставляемый сервером.

    Возвращает challengeId и сроки; неизвестный email — 404, неподтверждённый — 409.
    Требуются разрешённый Origin и X-CSRF-Token.
    """
    return await service.forgot_password(body.email, request_ip(request))


@router.post(
    "/password/reset", response_model=PasswordResetResponse, dependencies=[Depends(require_csrf)]
)
async def reset_password(
    body: ResetPasswordRequest, request: Request, response: Response, service: Service
):
    """Сохранить новый пароль по одноразовому коду и отозвать все сеансы аккаунта.

    Параметры:
    - body: challengeId — ID восстановления; code — шесть цифр из письма;
      newPassword — новый пароль от 12 до 128 символов.
    - request: IP соединения для ограничения попыток кода.
    - response: HTTP-ответ для удаления прежней refresh-cookie.
    - service: сервис авторизации, предоставляемый сервером.

    После сброса нужен обычный вход. Требуются Origin и CSRF.
    """
    await service.reset_password(
        body.challenge_id, body.code, body.new_password.get_secret_value(), request_ip(request)
    )
    clear_refresh_cookie(response)
    return PasswordResetResponse()
