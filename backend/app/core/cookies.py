"""Cookie 读写集中在这里，避免各处手写 `set_cookie` 参数不一致。

三个 Cookie 的定位：
- `eaw_access`：httpOnly，登录态本体，全站可用。
- `eaw_refresh`：httpOnly，只发往 `/api/v1/auth`，缩小暴露面。
- `eaw_csrf`：**故意不 httpOnly**，前端要读它放进请求头（双重提交）。
"""

from __future__ import annotations

from starlette.responses import Response

from app.core.config import get_settings


def _max_age_access() -> int:
    return get_settings().access_token_ttl_minutes * 60


def _max_age_refresh() -> int:
    return get_settings().refresh_token_ttl_days * 24 * 3600


def set_auth_cookies(response: Response, *, access: str, refresh: str, csrf: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.access_cookie_name,
        access,
        max_age=_max_age_access(),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.refresh_cookie_name,
        refresh,
        max_age=_max_age_refresh(),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        # 只给认证接口看，其它接口连这个 cookie 都收不到
        path="/api/v1/auth",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        max_age=_max_age_refresh(),
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def rotate_csrf_cookie(response: Response, csrf: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        max_age=_max_age_refresh(),
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.access_cookie_name, path="/")
    response.delete_cookie(settings.refresh_cookie_name, path="/api/v1/auth")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
