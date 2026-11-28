"""请求上下文：trace_id 用 contextvar 传递，日志与响应体共用同一个值。"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

TRACE_ID_HEADER = "X-Trace-Id"

_trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def set_trace_id(value: str) -> None:
    _trace_id.set(value)


def get_trace_id() -> str:
    """没有中间件包裹时（脚本、后台任务）返回一个稳定的占位值，不返回 None。"""
    value = _trace_id.get()
    if value is None:
        return "-"
    return value


def reset_trace_id() -> None:
    _trace_id.set(None)
