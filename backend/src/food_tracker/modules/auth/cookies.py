"""Единые имена, область пути и защитные флаги cookie авторизации.

Используется auth/router.py при входе/обновлении/выходе и обработчиком ошибки refresh.
Access выдаётся в JSON; refresh передаётся только в Secure/HttpOnly cookie.
"""

from fastapi import Request, Response

COOKIE_PATH = "/api/v1/auth"
COOKIE_REFRESH = "ft_refresh"
COOKIE_CSRF = "ft_csrf"


def cookie(response: Response, name: str, value: str, max_age: int):
    """Установить auth-cookie с одинаковыми защитными флагами и областью пути.

    Используется: auth.router.csrf и token_response.
    Параметры: response — HTTP-ответ; name — имя; value — строка; max_age — оставшийся срок в
    секундах.
    Меняет ответ: Secure/HttpOnly/Lax, путь /api/v1/auth и no-store; возвращает None.
    """
    response.set_cookie(
        name, value, max_age=max_age, httponly=True, secure=True, samesite="lax", path=COOKIE_PATH
    )
    response.headers["Cache-Control"] = "no-store"


def token_response(response: Response, request: Request, result):
    """Разделить результат входа на публичный access и HttpOnly refresh-cookie.

    Используется: verify_email, login и refresh в auth.router.
    Параметры: response — ответ; request — часы приложения; result — (TokenResponse, refresh, срок
    сеанса).
    Возвращает TokenResponse; refresh добавляет только в cookie с оставшимся абсолютным сроком.
    """
    dto, refresh, expiry = result
    cookie(
        response,
        COOKIE_REFRESH,
        refresh,
        max(0, int((expiry - request.app.state.clock()).total_seconds())),
    )
    return dto


def clear_refresh_cookie(response: Response) -> None:
    """Удалить cookie refresh с совпадающими путём и защитными флагами.

    Используется: logout, reset_password и обработчик ошибки refresh.
    Параметры: response — формируемый HTTP-ответ.
    Добавляет удаление cookie; отзыв серверного сеанса выполняет AuthService.
    """
    response.delete_cookie(
        COOKIE_REFRESH, path=COOKIE_PATH, secure=True, httponly=True, samesite="lax"
    )
