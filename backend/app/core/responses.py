"""统一响应封装。

业务接口（`/api/v1/**`）统一返回：

    {"code": "OK", "message": "ok", "data": <任意>, "trace_id": "<hex>"}

基础设施探针（`/healthz`、`/readyz`）**不套信封**，保持给 k8s / 监控直接可读。
错误响应由 `app/core/errors.py` 的处理器产出，字段一致。
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, Field

from app.core.context import get_trace_id

OK_CODE: Final = "OK"


class ApiEnvelope(BaseModel):
    code: str = OK_CODE
    message: str = "ok"
    data: Any = None
    trace_id: str = Field(default_factory=get_trace_id)


def ok(data: Any = None, *, message: str = "ok") -> ApiEnvelope:
    return ApiEnvelope(code=OK_CODE, message=message, data=data, trace_id=get_trace_id())
