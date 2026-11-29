"""CSRF 防护（plan §6.3）。

三道一起用，缺一道都能被绕过：

1. **双重提交**：`eaw_csrf` cookie（JS 可读）+ 请求头 `X-CSRF-Token` 必须相等。
2. **Origin 校验**：浏览器发起的写请求必须来自允许的来源。
3. **Fetch Metadata**：`Sec-Fetch-Site: cross-site` 直接拒。

为什么放在中间件而不是每个路由的依赖：依赖会被忘。中间件的默认是"拒绝"，
新加的路由自动受保护，只有显式白名单（登录）例外。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Final

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.context import get_trace_id
from app.core.logging import get_logger
from app.core.security import csrf_matches

logger = get_logger(__name__)

SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

# 只做来源校验、不做双重提交的路径：登录时还没有 CSRF cookie。
# 这不是放松——登录接口另有 Origin 校验，且它本身不读任何已有会话。
_ORIGIN_ONLY_PATHS: Final = frozenset({"/api/v1/auth/login"})

_CSRF_HEADER: Final = "X-CSRF-Token"


def _forbidden(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={
            "code": "CSRF_REJECTED",
            "message": message,
            "data": None,
            "trace_id": get_trace_id(),
        },
    )


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in SAFE_METHODS or not request.url.path.startswith("/api/v1"):
            return await call_next(request)

        settings = get_settings()

        # ---- Fetch Metadata：浏览器明确说是跨站，直接拒 ----
        fetch_site = request.headers.get("Sec-Fetch-Site")
        if fetch_site == "cross-site":
            logger.warning("拒绝跨站写请求 path=%s", request.url.path)
            return _forbidden("拒绝跨站请求")

        # ---- Origin：有就必须在允许列表里 ----
        origin = request.headers.get("Origin")
        if origin is not None:
            allowed = self._allowed_origins(request, settings.allowed_origins)
            if origin not in allowed:
                logger.warning("拒绝来源异常的写请求 origin=%s path=%s", origin, request.url.path)
                return _forbidden("请求来源不被允许")

        # ---- 双重提交 ----
        if request.url.path not in _ORIGIN_ONLY_PATHS:
            cookie_token = request.cookies.get(settings.csrf_cookie_name)
            header_token = request.headers.get(_CSRF_HEADER)
            if not csrf_matches(cookie_token, header_token):
                logger.warning("CSRF 令牌缺失或不匹配 path=%s", request.url.path)
                return _forbidden("CSRF 校验失败，请刷新页面后重试")

        return await call_next(request)

    @staticmethod
    def _allowed_origins(request: Request, dev_origins: list[str]) -> frozenset[str]:
        """同源永远允许；dev 额外放行 Vite 开发服务器。"""
        same_origin = f"{request.url.scheme}://{request.url.netloc}"
        return frozenset({same_origin, *dev_origins})
