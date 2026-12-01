"""Единые имена, область пути и защитные флаги cookie авторизации.

Используется auth/router.py при входе/обновлении/выходе и обработчиком ошибки refresh.
Access выдаётся в JSON; refresh передаётся только в Secure/HttpOnly cookie.
"""

from fastapi import Request, Response

COOKIE_PATH = "/api/v1/auth"
COOKIE_REFRESH = "ft_refresh"
COOKIE_CSRF = "ft_csrf"


def cookie(response: Response, name: str, value: str, max_age: int):
    """Установить cookie авторизации с едиными флагами безопасности и областью пути."""
    response.set_cookie(
        name, value, max_age=max_age, httponly=True, secure=True, samesite="lax", path=COOKIE_PATH
    )
    response.headers["Cache-Control"] = "no-store"


def token_response(response: Response, request: Request, result):
    """Выдать access в JSON и записать refresh в HttpOnly cookie до конца сеанса."""
    dto, refresh, expiry = result
    cookie(
        response,
        COOKIE_REFRESH,
        refresh,
        max(0, int((expiry - request.app.state.clock()).total_seconds())),
    )
    return dto


def clear_refresh_cookie(response: Response) -> None:
    """Удалить refresh-cookie с тем же путём и флагами, с которыми она была выдана."""
    response.delete_cookie(
        COOKIE_REFRESH, path=COOKIE_PATH, secure=True, httponly=True, samesite="lax"
    )
