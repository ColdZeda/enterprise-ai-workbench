"""错误类型与全局异常处理。

约定：
- 业务错误用 `AppError` 子类，**带稳定 code**（前端按 code 分支，不靠 message 匹配）。
- HTTP 状态码保持请求语义正确（404 就是 404），不要一律 200。
- 未捕获异常统一转 500，**不外泄堆栈**，只回 trace_id。
"""

from __future__ import annotations

from typing import Any, Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.context import get_trace_id
from app.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """所有可预期业务错误的基类。"""

    code: str = "ERROR"
    status_code: int = 400
    default_message: str = "请求处理失败"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        self.details = details
        super().__init__(self.message)


class BadRequestError(AppError):
    code = "BAD_REQUEST"
    status_code = 400
    default_message = "请求参数不合法"


class UnauthorizedError(AppError):
    code = "UNAUTHORIZED"
    status_code = 401
    default_message = "未登录或登录已失效"


class ForbiddenError(AppError):
    code = "FORBIDDEN"
    status_code = 403
    default_message = "没有权限执行该操作"


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status_code = 404
    default_message = "资源不存在"


class ConflictError(AppError):
    """并发冲突 / 状态机不允许 / 幂等键重复。前端据此提示"刷新后重试"。"""

    code = "CONFLICT"
    status_code = 409
    default_message = "数据已被修改，请刷新后重试"


class RateLimitedError(AppError):
    code = "RATE_LIMITED"
    status_code = 429
    default_message = "操作过于频繁，请稍后再试"


class ServiceUnavailableError(AppError):
    code = "SERVICE_UNAVAILABLE"
    status_code = 503
    default_message = "依赖服务暂不可用"


INTERNAL_ERROR_CODE: Final = "INTERNAL_ERROR"


def _envelope(code: str, message: str, *, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data, "trace_id": get_trace_id()}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        # 4xx 记 warning（业务拒绝），5xx 记 error
        log = logger.warning if exc.status_code < 500 else logger.error
        log("业务异常 code=%s status=%s message=%s", exc.code, exc.status_code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(exc.code, exc.message, data=exc.details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
        }.get(exc.status_code, f"HTTP_{exc.status_code}")
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(code, str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 只回字段路径与原因，不回原始输入值（可能含敏感数据）
        details = [
            {
                "loc": ".".join(str(p) for p in err.get("loc", ())),
                "type": err.get("type", ""),
                "msg": err.get("msg", ""),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_envelope("VALIDATION_FAILED", "参数校验失败", data=details),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未捕获异常 path=%s trace_id=%s", request.url.path, get_trace_id())
        return JSONResponse(
            status_code=500,
            content=_envelope(INTERNAL_ERROR_CODE, "服务内部错误，请把 trace_id 提供给管理员"),
        )
