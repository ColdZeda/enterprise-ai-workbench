"""中间件：trace_id 注入 + 访问日志。

trace_id 同时写进响应头 `X-Trace-Id` 与响应体，前端报错时把它带给后端即可定位。
客户端自带合法 trace_id 时沿用（便于跨服务串联），否则新生成。
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.context import TRACE_ID_HEADER, new_trace_id, reset_trace_id, set_trace_id
from app.core.logging import get_logger

logger = get_logger("app.access")

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

# 探针不记访问日志，避免刷屏
_SILENT_PATHS = frozenset({"/healthz", "/readyz"})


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
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            reset_trace_id()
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
