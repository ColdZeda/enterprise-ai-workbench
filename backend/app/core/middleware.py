"""中间件：trace_id 注入 + 访问日志 + 写操作审计。

trace_id 同时写进响应头 `X-Trace-Id` 与响应体，前端报错时把它带给后端即可定位。
客户端自带合法 trace_id 时沿用（便于跨服务串联），否则新生成。

**操作日志在响应之后写**：`session_scope()` 单独开会话，写完就提交，写失败只记 warning。
它不在业务事务里——日志插入失败不该把已经成功的业务拖回滚（plan §5.6 双轨纪律）。
因此 `sys_oper_log` 不设外键，也不该被任何业务外键引用。
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core import audit
from app.core.context import TRACE_ID_HEADER, new_trace_id, reset_trace_id, set_trace_id
from app.core.db import session_scope
from app.core.logging import get_logger
from app.models.system import OperLog

logger = get_logger("app.access")
audit_logger = get_logger("app.audit")

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

# 探针不记访问日志，避免刷屏
_SILENT_PATHS = frozenset({"/healthz", "/readyz"})

# 只记写操作：GET 访问日志里已经有，再来一份只是让表变大
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# 静默续期会被前端每个页面触发，记进来就是噪音
_AUDIT_SKIP_PATHS = frozenset({"/api/v1/auth/refresh"})


async def _write_oper_log(
    request: Request,
    *,
    status_code: int,
    duration_ms: int,
    trace_id: str,
) -> None:
    if request.method not in _WRITE_METHODS:
        return
    path = request.url.path
    if path in _SILENT_PATHS or path in _AUDIT_SKIP_PATHS or not path.startswith("/api/v1/"):
        return
    info = audit.read(request)
    ip = request.client.host if request.client else None
    try:
        async with session_scope() as session:
            session.add(
                OperLog(
                    trace_id=trace_id,
                    user_id=info.user_id,
                    username=info.username[:32],
                    module=info.module[:32],
                    action=info.action[:32],
                    method=request.method,
                    path=path[:255],
                    target_type=info.target_type,
                    target_id=info.target_id,
                    detail=info.detail,
                    ip=ip,
                    status_code=status_code,
                    duration_ms=duration_ms,
                )
            )
    except Exception:
        # 审计写不进去不能影响业务：业务响应已经出去了，这里只是少一条记录
        audit_logger.warning("操作日志写入失败 path=%s", path, exc_info=True)


class TraceIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming = request.headers.get(TRACE_ID_HEADER)
        trace_id = incoming if incoming and _TRACE_ID_RE.match(incoming) else new_trace_id()
        set_trace_id(trace_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            await _write_oper_log(
                request, status_code=500, duration_ms=elapsed_ms, trace_id=trace_id
            )
            raise
        finally:
            reset_trace_id()
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        await _write_oper_log(
            request, status_code=response.status_code, duration_ms=elapsed_ms, trace_id=trace_id
        )
        response.headers[TRACE_ID_HEADER] = trace_id
        if request.url.path not in _SILENT_PATHS:
            logger.info(
                "%s %s -> %s %.1fms trace=%s",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
                trace_id,
            )
        return response
